use std::collections::BTreeMap;
use std::fs::{self, OpenOptions};
use std::io::{Read, Write};
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode, Stdio};
use std::time::{SystemTime, UNIX_EPOCH};
use clap::{Parser, Subcommand};
use regex::{Regex, RegexBuilder};
use serde::{Deserialize, Serialize};

static EMBEDDED_CONFIG: &str = include_str!("../../config.json");

#[derive(Debug, Serialize, Deserialize, Clone, Default)]
struct ForbiddenCommand {
    pattern: String,
    reason: String,
}

#[derive(Debug, Serialize, Deserialize, Clone, Default)]
struct CommentKeepEntry {
    pattern: String,
    #[serde(default)]
    reason: String,
}

#[derive(Debug, Serialize, Deserialize, Clone, Default)]
struct Config {
    #[serde(default)]
    version: Option<String>,
    #[serde(default)]
    name: Option<String>,
    #[serde(default)]
    description: Option<String>,
    #[serde(default)]
    protected_files: Vec<String>,
    #[serde(default)]
    forbidden_commands: Vec<ForbiddenCommand>,
    #[serde(default)]
    secret_leak_patterns: Vec<String>,
    #[serde(default)]
    comment_keep_list: Vec<CommentKeepEntry>,
    #[serde(default)]
    path_tiers: Vec<PathTier>,
    #[serde(default)]
    stamp_mode: Option<String>,
    #[serde(default)]
    stamp_escape_after: Option<usize>,
    #[serde(default)]
    exam_files: Vec<String>,
}

#[derive(Debug, Serialize, Deserialize, Clone, Default)]
struct PathTier {
    name: String,
    #[serde(rename = "match", default)]
    patterns: Vec<String>,
    #[serde(default)]
    decision: String,
}

#[derive(Debug, Serialize, Deserialize, Clone, Default)]
struct WorkspaceConfig {
    #[serde(default)]
    protected_files: Vec<String>,
    #[serde(default)]
    forbidden_commands: Vec<ForbiddenCommand>,
    #[serde(default)]
    stamp_mode: Option<String>,
    #[serde(default)]
    stamp_escape_after: Option<usize>,
    #[serde(default)]
    exam_files: Vec<String>,
}

fn load_config() -> Config {
    let mut config: Config = serde_json::from_str(EMBEDDED_CONFIG).unwrap_or_default();

    if let Ok(exe_path) = std::env::current_exe() {
        if let Some(parent) = exe_path.parent() {
            let candidate = parent.join("../config.json");
            if candidate.is_file() {
                if let Ok(text) = fs::read_to_string(&candidate) {
                    if let Ok(disk_cfg) = serde_json::from_str::<Config>(&text) {
                        config = disk_cfg;
                    }
                }
            }
        }
    }

    let ws_cfg_path = Path::new(".guard-hooks.json");
    if ws_cfg_path.is_file() {
        if let Ok(text) = fs::read_to_string(ws_cfg_path) {
            if let Ok(ws_cfg) = serde_json::from_str::<WorkspaceConfig>(&text) {
                config.protected_files.extend(ws_cfg.protected_files);
                config.forbidden_commands.extend(ws_cfg.forbidden_commands);
                if ws_cfg.stamp_mode.is_some() {
                    config.stamp_mode = ws_cfg.stamp_mode;
                }
                if ws_cfg.stamp_escape_after.is_some() {
                    config.stamp_escape_after = ws_cfg.stamp_escape_after;
                }
                config.exam_files.extend(ws_cfg.exam_files);
            }
        }
    }

    config
}

fn is_protected_file(file_path: &str, config: &Config) -> bool {
    let path = Path::new(file_path);
    let file_name = path
        .file_name()
        .and_then(|s| s.to_str())
        .unwrap_or(file_path);

    for pattern in &config.protected_files {
        if glob_match::glob_match(pattern, file_name)
            || glob_match::glob_match(pattern, file_path)
            || file_name.eq_ignore_ascii_case(pattern)
            || file_path.eq_ignore_ascii_case(pattern)
        {
            return true;
        }
    }
    false
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum TierDecision {
    Deny,
    EscalateTier,
    EscalateUnclassified,
    AllowAudit,
}

impl TierDecision {
    fn severity(self) -> u8 {
        match self {
            TierDecision::Deny => 4,
            TierDecision::EscalateTier => 3,
            TierDecision::EscalateUnclassified => 2,
            TierDecision::AllowAudit => 1,
        }
    }

    fn ledger_name(self) -> &'static str {
        match self {
            TierDecision::Deny => "deny",
            TierDecision::EscalateTier | TierDecision::EscalateUnclassified => "escalate",
            TierDecision::AllowAudit => "allow-audit",
        }
    }
}

#[derive(Debug, Clone)]
struct TierOutcome {
    decision: TierDecision,
    tier: String,
    target: String,
}

fn normalize_path_token(raw: &str) -> String {
    let mut token = raw.trim_matches(|c| c == '\'' || c == '"').to_string();
    if token.starts_with('~') && (token.len() == 1 || token.as_bytes()[1] == b'/') {
        if let Ok(home) = std::env::var("HOME") {
            if !home.is_empty() {
                token = format!("{}{}", home, &token[1..]);
            }
        }
    }
    for (var, fallback) in [("HOME", None), ("TMPDIR", Some("/tmp"))] {
        let value = std::env::var(var)
            .ok()
            .filter(|v| !v.is_empty())
            .or_else(|| fallback.map(str::to_string));
        if let Some(value) = value {
            token = token.replace(&format!("${}", var), &value);
        }
    }
    while token.len() > 1 && token.ends_with('/') {
        token.pop();
    }
    token
}

fn is_absolute_ish(cleaned: &str) -> bool {
    cleaned.starts_with('/')
        || cleaned.starts_with('~')
        || cleaned.starts_with("$HOME")
        || cleaned.starts_with("$TMPDIR")
        || cleaned.starts_with('*')
}

fn tier_glob_match(pattern: &str, token: &str) -> bool {
    if let Some(prefix) = pattern.strip_suffix("/**") {
        // `/**` requires the separator: a tier root never matches itself, so
        // /tmp stays unclassified even though /tmp/** is a scratch tier.
        return token.starts_with(prefix)
            && token.len() > prefix.len() + 1
            && token.as_bytes()[prefix.len()] == b'/'
            && glob_match::glob_match(pattern, token);
    }
    glob_match::glob_match(pattern, token)
}

fn tier_matches(tier: &PathTier, token: &str) -> bool {
    let basename = Path::new(token)
        .file_name()
        .and_then(|s| s.to_str())
        .unwrap_or(token);
    for raw_pattern in &tier.patterns {
        let pattern = normalize_path_token(raw_pattern);
        let full_path = if pattern.contains('/') {
            tier_glob_match(&pattern, token)
        } else {
            glob_match::glob_match(&pattern, token)
        };
        if full_path
            || glob_match::glob_match(&pattern, basename)
            || basename.eq_ignore_ascii_case(&pattern)
            || token.eq_ignore_ascii_case(&pattern)
        {
            return true;
        }
    }
    false
}

fn classify_target(cleaned_token: &str, config: &Config) -> TierOutcome {
    let token = normalize_path_token(cleaned_token);
    for tier in &config.path_tiers {
        if tier_matches(tier, &token) {
            let decision = match tier.decision.as_str() {
                "deny" => TierDecision::Deny,
                "allow-audit" => TierDecision::AllowAudit,
                // Unknown decision strings keep the default-deny posture
                // rather than silently permitting a path.
                _ => TierDecision::EscalateTier,
            };
            return TierOutcome {
                decision,
                tier: tier.name.clone(),
                target: token,
            };
        }
    }
    TierOutcome {
        decision: TierDecision::EscalateUnclassified,
        tier: "unclassified".to_string(),
        target: token,
    }
}

fn evaluate_rm_tiers(cmd: &str, config: &Config) -> Option<TierOutcome> {
    if config.path_tiers.is_empty() {
        return None;
    }
    let rm_re = Regex::new(r"\brm\s").ok()?;
    let start = rm_re.find(cmd)?.start();
    let mut tokens = cmd[start..].split_whitespace();
    tokens.next()?;
    let mut recursive_flag = false;
    let mut targets: Vec<&str> = Vec::new();
    for token in tokens {
        if token == "--" {
            continue;
        }
        if token.starts_with('-') {
            // Letters before `=` only: the old pattern over-matched flags here
            // (--interactive=never counted) and parity keeps that.
            let letters = token.split('=').next().unwrap_or("");
            if letters.contains('r') || letters.contains('R') {
                recursive_flag = true;
            }
        } else {
            targets.push(token);
        }
    }
    if !recursive_flag {
        return None;
    }
    let mut worst: Option<TierOutcome> = None;
    for target in targets {
        let cleaned = target.trim_matches(|c| c == '\'' || c == '"');
        if !is_absolute_ish(cleaned) {
            continue;
        }
        let outcome = classify_target(cleaned, config);
        let tougher = worst
            .as_ref()
            .map_or(true, |w| outcome.decision.severity() > w.decision.severity());
        if tougher {
            worst = Some(outcome);
        }
    }
    worst
}

#[derive(Serialize)]
struct AuditEntry {
    at: String,
    decision: String,
    tier: String,
    command: String,
    reason: String,
}

fn utc_now_iso() -> String {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0);
    let days = secs.div_euclid(86_400);
    let secs_of_day = secs.rem_euclid(86_400);
    let (hour, minute, second) = (
        secs_of_day / 3_600,
        (secs_of_day % 3_600) / 60,
        secs_of_day % 60,
    );
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z.rem_euclid(146_097);
    let yoe = (doe - doe / 1_460 + doe / 36_524 - doe / 146_096) / 365;
    let mut year = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    if month <= 2 {
        year += 1;
    }
    format!("{year:04}-{month:02}-{day:02}T{hour:02}:{minute:02}:{second:02}Z")
}

fn append_audit(decision: &str, tier: &str, command: &str, reason: &str) {
    let path = match std::env::var("GUARD_AUDIT_LOG") {
        Ok(p) if !p.is_empty() => PathBuf::from(p),
        _ => PathBuf::from(format!(
            "{}/.local/state/guard-hooks/decisions.jsonl",
            std::env::var("HOME").unwrap_or_else(|_| ".".to_string())
        )),
    };
    let entry = AuditEntry {
        at: utc_now_iso(),
        decision: decision.to_string(),
        tier: tier.to_string(),
        command: command.to_string(),
        reason: reason.to_string(),
    };
    // Tripwire, not dependency: a ledger failure must never flip a decision,
    // so every append is wrapped and its error dropped.
    if let Some(parent) = path.parent().filter(|p| !p.as_os_str().is_empty()) {
        let _ = fs::create_dir_all(parent);
    }
    if let Ok(line) = serde_json::to_string(&entry) {
        let _ = OpenOptions::new()
            .create(true)
            .append(true)
            .open(&path)
            .and_then(|mut file| file.write_all(format!("{}\n", line).as_bytes()));
    }
}

fn check_file_action(action: &str, file: &str, config: &Config) -> Result<(), String> {
    let act = action.to_lowercase();
    if act == "delete" || act == "remove" || act == "overwrite" || act == "truncate" {
        if is_protected_file(file, config) {
            return Err(format!(
                "🛑 [GUARD-HOOK ERROR] Protected file '{}' cannot be {}d! (Kem Glitch Law: hooks always run regardless of prompt)",
                file, action
            ));
        }
    }
    Ok(())
}

fn forbidden_sweep(cmd: &str, config: &Config) -> Result<(), String> {
    for item in &config.forbidden_commands {
        if let Ok(re) = RegexBuilder::new(&item.pattern).case_insensitive(true).build() {
            if re.is_match(cmd) {
                return Err(format!(
                    "🛑 [GUARD-HOOK BLOCKED] Command halted by deterministic hook: {} (Pattern: '{}')",
                    item.reason, item.pattern
                ));
            }
        }
    }
    Ok(())
}

fn rm_protected_sweep(cmd: &str, config: &Config) -> Result<(), String> {
    if let Ok(rm_re) = Regex::new(r"\brm\s+.*") {
        if rm_re.is_match(cmd) {
            for token in cmd.split_whitespace() {
                let cleaned = token.trim_matches(|c| c == '\'' || c == '"');
                if is_protected_file(cleaned, config) {
                    return Err(format!(
                        "🛑 [GUARD-HOOK BLOCKED] Attempting to delete protected file '{}'! Intercepted before execution.",
                        cleaned
                    ));
                }
            }
        }
    }
    Ok(())
}

fn secret_sweep(cmd: &str, config: &Config) -> Result<(), String> {
    for sec_pat in &config.secret_leak_patterns {
        if let Ok(re) = Regex::new(sec_pat) {
            if re.is_match(cmd) {
                return Err(
                    "🛑 [GUARD-HOOK BLOCKED] Command contains exposed plaintext API key or private key! (Masked by secret shield)".to_string(),
                );
            }
        }
    }
    Ok(())
}

fn classic_gates(cmd: &str, config: &Config) -> Result<(), String> {
    forbidden_sweep(cmd, config)?;
    rm_protected_sweep(cmd, config)?;
    secret_sweep(cmd, config)
}

fn tier_block_message(outcome: &TierOutcome, cmd: &str) -> String {
    match outcome.decision {
        TierDecision::Deny => format!(
            "🛑 [GUARD-HOOK BLOCKED] Tier '{}' denies recursive rm on protected target '{}'! Intercepted before execution.",
            outcome.tier, outcome.target
        ),
        TierDecision::EscalateTier => format!(
            "🛑 [GUARD-HOOK ESCALATED] Tier '{}' requires the operator's approval for recursive rm on '{}'. Ask the operator before running: {}",
            outcome.tier, outcome.target, cmd
        ),
        TierDecision::EscalateUnclassified => format!(
            "🛑 [GUARD-HOOK ESCALATED] No path tier classifies recursive rm target '{}' (default-deny). Ask the operator before running: {}",
            outcome.target, cmd
        ),
        TierDecision::AllowAudit => String::new(),
    }
}

fn check_command(cmd: &str, config: &Config) -> Result<(), String> {
    forbidden_sweep(cmd, config)?;

    let mut deferred: Option<TierOutcome> = None;
    if !config.path_tiers.is_empty() {
        if let Some(outcome) = evaluate_rm_tiers(cmd, config) {
            match outcome.decision {
                TierDecision::Deny => {
                    append_audit(
                        outcome.decision.ledger_name(),
                        &outcome.tier,
                        cmd,
                        &format!(
                            "tier '{}' denies recursive rm on protected target {}",
                            outcome.tier, outcome.target
                        ),
                    );
                    return Err(tier_block_message(&outcome, cmd));
                }
                TierDecision::EscalateTier => {
                    append_audit(
                        outcome.decision.ledger_name(),
                        &outcome.tier,
                        cmd,
                        &format!(
                            "tier '{}' requires operator approval for recursive rm on {}",
                            outcome.tier, outcome.target
                        ),
                    );
                    return Err(tier_block_message(&outcome, cmd));
                }
                TierDecision::EscalateUnclassified => {
                    append_audit(
                        outcome.decision.ledger_name(),
                        "unclassified",
                        cmd,
                        "no path tier classifies the recursive rm target (default-deny)",
                    );
                    return Err(tier_block_message(&outcome, cmd));
                }
                TierDecision::AllowAudit => {
                    // Deferred: the classic gates still run and stay hard, and
                    // the ledger entry lands only if the command is finally
                    // permitted.
                    deferred = Some(outcome);
                }
            }
        }
    }

    rm_protected_sweep(cmd, config)?;
    secret_sweep(cmd, config)?;

    if let Some(outcome) = deferred {
        append_audit(
            outcome.decision.ledger_name(),
            &outcome.tier,
            cmd,
            &format!(
                "tier '{}' permits recursive rm on {}; audited",
                outcome.tier, outcome.target
            ),
        );
    }
    Ok(())
}

fn run_via_shell(cmd_str: &str) -> i32 {
    match Command::new("sh")
        .arg("-c")
        .arg(cmd_str)
        .stdin(Stdio::inherit())
        .stdout(Stdio::inherit())
        .stderr(Stdio::inherit())
        .status()
    {
        Ok(status) => status.code().unwrap_or(1),
        Err(e) => {
            eprintln!("[guard-hooks] Execution failed: {}", e);
            1
        }
    }
}

fn wrap_execution(cmd_tokens: &[String], config: &Config) -> i32 {
    let cmd_str = cmd_tokens.join(" ");
    if let Err(msg) = check_command(&cmd_str, config) {
        eprintln!("{}", msg);
        return 1;
    }

    run_via_shell(&cmd_str)
}

fn allow_execution(reason: &str, cmd_tokens: &[String], config: &Config) -> i32 {
    let cmd_str = cmd_tokens.join(" ");
    let operator_run_it = format!(
        "🛑 [guard-hooks] 'allow' cannot override this decision. If the operator approves, run the command yourself in your own shell: {}",
        cmd_str
    );
    let mut bypass_tier = String::from("unclassified");

    if !config.path_tiers.is_empty() {
        if let Some(outcome) = evaluate_rm_tiers(&cmd_str, config) {
            match outcome.decision {
                TierDecision::Deny => {
                    append_audit(
                        outcome.decision.ledger_name(),
                        &outcome.tier,
                        &cmd_str,
                        &format!(
                            "allow attempted (reason: {}) but tier '{}' denies recursive rm on {}",
                            reason, outcome.tier, outcome.target
                        ),
                    );
                    eprintln!("{}", tier_block_message(&outcome, &cmd_str));
                    eprintln!("{}", operator_run_it);
                    return 1;
                }
                TierDecision::EscalateTier => {
                    append_audit(
                        outcome.decision.ledger_name(),
                        &outcome.tier,
                        &cmd_str,
                        &format!(
                            "allow attempted (reason: {}) but tier '{}' requires operator approval for recursive rm on {}",
                            reason, outcome.tier, outcome.target
                        ),
                    );
                    eprintln!("{}", tier_block_message(&outcome, &cmd_str));
                    eprintln!("{}", operator_run_it);
                    return 1;
                }
                TierDecision::AllowAudit | TierDecision::EscalateUnclassified => {
                    // `allow` overrides only the rule-5 default-deny for
                    // unclassified paths; tier-matched decisions keep their
                    // values and classic gates stay hard either way.
                    bypass_tier = outcome.tier.clone();
                }
            }
        }
    }

    if let Err(msg) = classic_gates(&cmd_str, config) {
        eprintln!("{}", msg);
        eprintln!("{}", operator_run_it);
        return 1;
    }

    append_audit(
        "bypass",
        &bypass_tier,
        &cmd_str,
        &format!("operator allow (reason: {})", reason),
    );
    run_via_shell(&cmd_str)
}

fn protect_file(file_name: &str) {
    let cfg_path = PathBuf::from(".guard-hooks.json");
    let mut ws_cfg = if cfg_path.is_file() {
        fs::read_to_string(&cfg_path)
            .ok()
            .and_then(|t| serde_json::from_str::<WorkspaceConfig>(&t).ok())
            .unwrap_or_default()
    } else {
        WorkspaceConfig::default()
    };

    if !ws_cfg.protected_files.iter().any(|f| f == file_name) {
        ws_cfg.protected_files.push(file_name.to_string());
    }

    if let Ok(json_str) = serde_json::to_string_pretty(&ws_cfg) {
        let _ = fs::write(&cfg_path, json_str);
        println!(
            "[guard-hooks] Added '{}' to local protection list at {}",
            file_name,
            cfg_path.display()
        );
    }
}

fn check_staged_git(config: &Config) -> i32 {
    let names_out = Command::new("git")
        .args(["diff", "--cached", "--name-only"])
        .output();

    if let Ok(out) = names_out {
        if !out.status.success() {
            return 0;
        }
        let stdout = String::from_utf8_lossy(&out.stdout);
        for line in stdout.lines() {
            let f = line.trim();
            if !f.is_empty() && is_protected_file(f, config) {
                eprintln!(
                    "🛑 [GUARD-HOOK REJECTED] Cannot commit protected file: '{}'!",
                    f
                );
                return 1;
            }
        }
    }

    let diff_out = Command::new("git").args(["diff", "--cached"]).output();

    if let Ok(out) = diff_out {
        let diff_text = String::from_utf8_lossy(&out.stdout);
        for sec_pat in &config.secret_leak_patterns {
            if let Ok(re) = Regex::new(sec_pat) {
                if re.is_match(&diff_text) {
                    eprintln!(
                        "🛑 [GUARD-HOOK REJECTED] Commit aborted: Secret key leak detected in staged diff!"
                    );
                    return 1;
                }
            }
        }
    }

    println!("✅ [guard-hooks] Staged changes passed all deterministic safety checks.");
    0
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum DiffLineKind {
    Added,
    Context,
}

#[derive(Debug, Clone)]
struct DiffLine {
    kind: DiffLineKind,
    file: String,
    lineno: usize,
    content: String,
}

#[derive(Debug, Serialize)]
struct CommentViolation {
    file: String,
    line: usize,
    text: String,
}

#[derive(Debug, Serialize)]
struct CommentReport {
    command: &'static str,
    clean: bool,
    files_checked: usize,
    added_lines: usize,
    added_comment_lines: usize,
    violations: Vec<CommentViolation>,
}

/// Parse a unified diff into the new-file line stream.
///
/// Only added (`+`) and context (` `) lines are kept; deletions, hunk
/// headers, file headers and the `\ No newline` marker are structural noise.
fn parse_unified_diff(diff: &str) -> Vec<DiffLine> {
    let hunk = Regex::new(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@").expect("hunk header regex");
    let mut out: Vec<DiffLine> = Vec::new();
    let mut file = String::from("<unknown>");
    let mut in_hunk = false;
    let mut new_no: usize = 0;

    for raw in diff.lines() {
        if !in_hunk {
            if let Some(rest) = raw.strip_prefix("+++ ") {
                let path = rest.split('\t').next().unwrap_or(rest).trim();
                if path != "/dev/null" {
                    let cleaned = path
                        .strip_prefix("b/")
                        .or_else(|| path.strip_prefix("a/"))
                        .unwrap_or(path);
                    file = cleaned.to_string();
                }
                continue;
            }
            if raw.starts_with("--- ")
                || raw.starts_with("diff --git")
                || raw.starts_with("index ")
                || raw.starts_with("new file mode")
                || raw.starts_with("deleted file mode")
                || raw.starts_with("old mode")
                || raw.starts_with("new mode")
                || raw.starts_with("similarity index")
                || raw.starts_with("dissimilarity index")
                || raw.starts_with("rename from")
                || raw.starts_with("rename to")
                || raw.starts_with("copy from")
                || raw.starts_with("copy to")
                || raw.starts_with("Binary files")
                || raw.starts_with("GIT binary patch")
            {
                continue;
            }
            if let Some(caps) = hunk.captures(raw) {
                new_no = caps[1].parse().unwrap_or(1);
                in_hunk = true;
            }
            continue;
        }

        if raw.starts_with("@@") {
            if let Some(caps) = hunk.captures(raw) {
                new_no = caps[1].parse().unwrap_or(1);
            }
            continue;
        }
        if raw.starts_with("\\ No newline") {
            continue;
        }
        if raw.starts_with("diff --git") {
            in_hunk = false;
            continue;
        }
        if let Some(rest) = raw.strip_prefix('+') {
            out.push(DiffLine {
                kind: DiffLineKind::Added,
                file: file.clone(),
                lineno: new_no,
                content: rest.to_string(),
            });
            new_no += 1;
        } else if raw.starts_with('-') {
            // Deleted line: consumes only the pre-image line counter.
        } else if let Some(rest) = raw.strip_prefix(' ') {
            out.push(DiffLine {
                kind: DiffLineKind::Context,
                file: file.clone(),
                lineno: new_no,
                content: rest.to_string(),
            });
            new_no += 1;
        } else if raw.is_empty() {
            out.push(DiffLine {
                kind: DiffLineKind::Context,
                file: file.clone(),
                lineno: new_no,
                content: String::new(),
            });
            new_no += 1;
        }
    }

    out
}

fn is_comment_line(trimmed: &str) -> bool {
    trimmed.starts_with("//")
        || trimmed.starts_with("/*")
        || (trimmed.starts_with('#') && !trimmed.starts_with("#!"))
        || trimmed.starts_with("--")
}

fn compiles_keep_list(config: &Config) -> Vec<Regex> {
    config
        .comment_keep_list
        .iter()
        .filter_map(|entry| {
            RegexBuilder::new(&entry.pattern)
                .case_insensitive(true)
                .build()
                .ok()
        })
        .collect()
}

fn kept_by_list(trimmed: &str, keep: &[Regex]) -> bool {
    keep.iter().any(|re| re.is_match(trimmed))
}

/// Returns `start` for a single-line block or an unterminated one.
fn doc_block_end(lines: &[DiffLine], start: usize) -> usize {
    let opener = lines[start].content.trim();
    if !opener.starts_with("/**") || opener.contains("*/") {
        return start;
    }
    for (offset, line) in lines.iter().enumerate().skip(start + 1) {
        if line.file != lines[start].file {
            break;
        }
        if line.content.contains("*/") {
            return offset;
        }
    }
    start
}

/// A doc comment survives the gate only when an added `export`, `pub ` or
/// top-level `def ` shows up within the next three diff lines.
fn doc_has_public_sibling(lines: &[DiffLine], index: usize) -> bool {
    let file = &lines[index].file;
    let mut seen = 0usize;
    for line in lines.iter().skip(index + 1) {
        if &line.file != file {
            break;
        }
        seen += 1;
        if seen > 3 {
            break;
        }
        if line.kind != DiffLineKind::Added {
            continue;
        }
        let trimmed = line.content.trim();
        let top_level_def = line.content.starts_with("def ");
        if trimmed.contains("export") || trimmed.starts_with("pub ") || top_level_def {
            return true;
        }
    }
    false
}

fn is_code_file(path: &str) -> bool {
    let lower = path.to_ascii_lowercase();
    let name = lower.rsplit('/').next().unwrap_or("");
    if matches!(name, "dockerfile" | "makefile" | "justfile") {
        return true;
    }
    matches!(
        lower.rsplit('.').next().unwrap_or(""),
        "ts" | "tsx"
            | "js"
            | "jsx"
            | "mjs"
            | "cjs"
            | "py"
            | "rs"
            | "go"
            | "java"
            | "c"
            | "h"
            | "cc"
            | "cpp"
            | "rb"
            | "sh"
            | "php"
            | "kt"
            | "swift"
    )
}

fn analyze_comments(diff: &str, config: &Config) -> CommentReport {
    let lines = parse_unified_diff(diff);
    let keep = compiles_keep_list(config);
    let mut violations: Vec<CommentViolation> = Vec::new();
    let mut added_lines = 0usize;
    let mut added_comment_lines = 0usize;
    let mut files: Vec<String> = Vec::new();
    let mut open_block = false;
    let mut in_doc_block = false;
    let mut doc_block_kept = false;
    let mut current_file = String::new();

    for (index, line) in lines.iter().enumerate() {
        if line.file != current_file {
            current_file = line.file.clone();
            open_block = false;
            in_doc_block = false;
            doc_block_kept = false;
        }
        if !is_code_file(&line.file) {
            continue;
        }

        let trimmed = line.content.trim();

        let comment_text = open_block || is_comment_line(trimmed);
        let opens_block = !open_block && trimmed.starts_with("/*");
        let closes_block = comment_text && trimmed.contains("*/");

        if opens_block {
            if trimmed.starts_with("/**") {
                let end = doc_block_end(&lines, index);
                doc_block_kept = doc_has_public_sibling(&lines, end);
                in_doc_block = !closes_block && end != index;
            } else {
                doc_block_kept = false;
                in_doc_block = false;
            }
        }

        if line.kind == DiffLineKind::Added {
            added_lines += 1;
            if !files.iter().any(|f| f == &line.file) {
                files.push(line.file.clone());
            }
            if comment_text {
                added_comment_lines += 1;
                if !trimmed.is_empty() {
                    let doc_kept = if opens_block {
                        trimmed.starts_with("/**") && doc_block_kept
                    } else if in_doc_block {
                        doc_block_kept
                    } else if trimmed.starts_with("///")
                        || trimmed.starts_with("//!")
                        || trimmed.starts_with("*/")
                    {
                        doc_has_public_sibling(&lines, index)
                    } else {
                        false
                    };

                    if !(doc_kept || kept_by_list(trimmed, &keep)) {
                        violations.push(CommentViolation {
                            file: line.file.clone(),
                            line: line.lineno,
                            text: trimmed.to_string(),
                        });
                    }
                }
            }
        }

        if open_block && closes_block {
            open_block = false;
        } else if opens_block && !closes_block {
            open_block = true;
        }
        if in_doc_block && closes_block {
            in_doc_block = false;
        }
    }

    CommentReport {
        command: "check-comments",
        clean: violations.is_empty(),
        files_checked: files.len(),
        added_lines,
        added_comment_lines,
        violations,
    }
}

fn check_comments_gate(config: &Config, diff_file: Option<&Path>, json: bool) -> i32 {
    let diff_text = match diff_file {
        Some(path) => match fs::read_to_string(path) {
            Ok(text) => text,
            Err(e) => {
                eprintln!(
                    "[guard-hooks] Error: cannot read diff file '{}': {}",
                    path.display(),
                    e
                );
                return 1;
            }
        },
        None => match Command::new("git")
            .args(["diff", "--cached", "-U3"])
            .output()
        {
            Ok(out) if out.status.success() => String::from_utf8_lossy(&out.stdout).to_string(),
            Ok(_) => {
                eprintln!("[guard-hooks] Warning: git diff --cached failed; comment gate skipped.");
                return 0;
            }
            Err(e) => {
                eprintln!(
                    "[guard-hooks] Warning: cannot run git ({}); comment gate skipped.",
                    e
                );
                return 0;
            }
        },
    };

    let report = analyze_comments(&diff_text, config);

    if json {
        match serde_json::to_string_pretty(&report) {
            Ok(text) => println!("{}", text),
            Err(e) => eprintln!("[guard-hooks] Failed to serialise report: {}", e),
        }
    } else if report.clean {
        println!(
            "✅ [guard-hooks] Comment gate passed: {} added line(s), {} comment line(s), no violations.",
            report.added_lines, report.added_comment_lines
        );
    } else {
        for v in &report.violations {
            println!("{}:{}: {}", v.file, v.line, v.text);
        }
        println!(
            "🛑 [guard-hooks] Comment gate: {} violation(s) in {} added line(s). A comment is kept only when it matches the keep-list (license/copyright, tool directives, shebang) or is a doc comment attached to a public or exported definition; everything else is a violation.",
            report.violations.len(),
            report.added_lines
        );
    }

    if report.clean { 0 } else { 1 }
}

fn stamp_state_path(override_path: Option<&Path>) -> PathBuf {
    if let Some(p) = override_path {
        return p.to_path_buf();
    }
    if let Ok(p) = std::env::var("GUARD_STAMP_STATE") {
        if !p.is_empty() {
            return PathBuf::from(p);
        }
    }
    PathBuf::from(format!(
        "{}/.local/state/guard-hooks/stamp-state.json",
        std::env::var("HOME").unwrap_or_else(|_| ".".to_string())
    ))
}

fn load_stamp_state(path: &Path) -> BTreeMap<String, usize> {
    if let Ok(text) = fs::read_to_string(path) {
        if let Ok(map) = serde_json::from_str::<BTreeMap<String, usize>>(&text) {
            return map;
        }
    }
    BTreeMap::new()
}

fn save_stamp_state(path: &Path, state: &BTreeMap<String, usize>) {
    if let Some(parent) = path.parent().filter(|p| !p.as_os_str().is_empty()) {
        let _ = fs::create_dir_all(parent);
    }
    if let Ok(text) = serde_json::to_string(state) {
        let _ = fs::write(path, text);
    }
}

fn check_stamp_gate(
    config: &Config,
    file: Option<&Path>,
    message: Option<&str>,
    mode: Option<&str>,
    allow_none: bool,
    escape_after: Option<usize>,
    state_file: Option<&Path>,
    session: Option<&str>,
    json: bool,
) -> i32 {
    let raw_mode = mode
        .map(str::to_string)
        .or_else(|| std::env::var("GUARD_STAMP_MODE").ok().filter(|s| !s.is_empty()))
        .or_else(|| config.stamp_mode.clone())
        .unwrap_or_else(|| "observe".to_string())
        .to_ascii_lowercase();
    let resolved_mode = match raw_mode.as_str() {
        "off" | "observe" | "enforce" => raw_mode,
        _ => "observe".to_string(),
    };
    let esc_limit = escape_after.or(config.stamp_escape_after).unwrap_or(2);
    let allow_none_flag = allow_none
        || std::env::var("GUARD_ALLOW_VERIFIED_NONE").ok().as_deref() == Some("1");

    let raw_msg = if let Some(msg) = message {
        msg.to_string()
    } else if let Some(path) = file {
        match fs::read_to_string(path) {
            Ok(text) => text,
            Err(e) => {
                let reason = format!("cannot read commit message '{}': {}", path.display(), e);
                if json {
                    println!(
                        "{}",
                        serde_json::json!({
                            "command": "check-stamp",
                            "allowed": false,
                            "mode": resolved_mode,
                            "reason": reason
                        })
                    );
                } else {
                    eprintln!("🛑 [guard-hooks] {}", reason);
                }
                return 1;
            }
        }
    } else {
        let mut buf = String::new();
        let _ = std::io::stdin().read_to_string(&mut buf);
        buf
    };

    let active_lines: Vec<&str> = raw_msg
        .lines()
        .filter(|ln| !ln.trim_start().starts_with('#'))
        .collect();
    let cleaned_msg = active_lines.join("\n");
    let first_nonempty = active_lines
        .iter()
        .map(|ln| ln.trim())
        .find(|ln| !ln.is_empty())
        .unwrap_or("");

    let state_path = stamp_state_path(state_file);
    let sess_key = session
        .map(str::to_string)
        .or_else(|| std::env::var("GUARD_SESSION_ID").ok().filter(|s| !s.is_empty()))
        .unwrap_or_else(|| {
            std::env::current_dir()
                .map(|p| p.display().to_string())
                .unwrap_or_else(|_| "default".to_string())
        });

    if first_nonempty.starts_with("Merge ")
        || first_nonempty.starts_with("Revert ")
        || first_nonempty.starts_with("fixup! ")
        || first_nonempty.starts_with("squash! ")
    {
        if json {
            println!(
                "{}",
                serde_json::json!({
                    "command": "check-stamp",
                    "allowed": true,
                    "mode": resolved_mode,
                    "verified_by": "exempt",
                    "escaped": false,
                    "reason": "merge/revert/fixup commit exempt"
                })
            );
        } else {
            println!("✅ [guard-hooks] Exempt commit message permitted.");
        }
        return 0;
    }

    let stamp_re = RegexBuilder::new(r"^Verified-by:\s*(.+?)\s*$")
        .case_insensitive(true)
        .multi_line(true)
        .build()
        .expect("verified-by regex");
    let stamp_val: Option<String> = stamp_re
        .captures_iter(&cleaned_msg)
        .last()
        .and_then(|c| c.get(1))
        .map(|m| m.as_str().trim().to_string());
    let valid_stamp = stamp_val
        .as_deref()
        .map(|v| !v.is_empty() && (!v.eq_ignore_ascii_case("none") || allow_none_flag))
        .unwrap_or(false);

    if valid_stamp {
        let val = stamp_val.unwrap_or_default();
        let mut state = load_stamp_state(&state_path);
        if state.get(&sess_key).copied().unwrap_or(0) != 0 {
            state.insert(sess_key, 0);
            save_stamp_state(&state_path, &state);
        }
        if json {
            println!(
                "{}",
                serde_json::json!({
                    "command": "check-stamp",
                    "allowed": true,
                    "mode": resolved_mode,
                    "verified_by": val,
                    "escaped": false,
                    "reason": "Verified-by trailer present"
                })
            );
        } else {
            println!("✅ [guard-hooks] Commit stamp verified: {}", val);
        }
        return 0;
    }

    let miss_reason = if stamp_val
        .as_deref()
        .map(|v| v.eq_ignore_ascii_case("none"))
        .unwrap_or(false)
        && !allow_none_flag
    {
        "Verified-by: none requires --allow-none or GUARD_ALLOW_VERIFIED_NONE=1"
    } else {
        "commit missing `Verified-by: <command or skill>` trailer"
    };

    if resolved_mode == "off" {
        if json {
            println!(
                "{}",
                serde_json::json!({
                    "command": "check-stamp",
                    "allowed": true,
                    "mode": "off",
                    "verified_by": stamp_val,
                    "escaped": false,
                    "reason": "stamp mode off"
                })
            );
        }
        return 0;
    }

    if resolved_mode == "observe" {
        append_audit("observe-miss", "stamp", "check-stamp", miss_reason);
        if json {
            println!(
                "{}",
                serde_json::json!({
                    "command": "check-stamp",
                    "allowed": true,
                    "mode": "observe",
                    "observed_miss": true,
                    "verified_by": stamp_val,
                    "escaped": false,
                    "reason": miss_reason
                })
            );
        } else {
            eprintln!("⚠️ [guard-hooks] (observe) {}", miss_reason);
        }
        return 0;
    }

    let mut state = load_stamp_state(&state_path);
    let prior_blocks = state.get(&sess_key).copied().unwrap_or(0);
    if esc_limit > 0 && prior_blocks >= esc_limit {
        state.insert(sess_key, 0);
        save_stamp_state(&state_path, &state);
        let reason = format!("{}; allowed via {}-block escape hatch", miss_reason, esc_limit);
        append_audit("escape-allow", "stamp", "check-stamp", &reason);
        if json {
            println!(
                "{}",
                serde_json::json!({
                    "command": "check-stamp",
                    "allowed": true,
                    "mode": "enforce",
                    "verified_by": stamp_val,
                    "escaped": true,
                    "blocks": prior_blocks,
                    "reason": reason
                })
            );
        } else {
            eprintln!("⚠️ [guard-hooks] {}", reason);
        }
        return 0;
    }

    let new_blocks = prior_blocks + 1;
    state.insert(sess_key, new_blocks);
    save_stamp_state(&state_path, &state);
    append_audit("deny", "stamp", "check-stamp", miss_reason);
    if json {
        println!(
            "{}",
            serde_json::json!({
                "command": "check-stamp",
                "allowed": false,
                "mode": "enforce",
                "verified_by": stamp_val,
                "escaped": false,
                "blocks": new_blocks,
                "reason": miss_reason
            })
        );
    } else {
        eprintln!(
            "🛑 [guard-hooks] Commit blocked ({}/{}): {}",
            new_blocks, esc_limit, miss_reason
        );
    }
    1
}

fn matches_exam_pattern(rel_path: &str, pattern: &str) -> bool {
    let norm_owned = rel_path.trim_start_matches("./").replace('\\', "/");
    let pat_owned = pattern.trim_start_matches("./").replace('\\', "/");
    let norm = norm_owned.as_str();
    let pat = pat_owned.as_str();
    if let Some(prefix_raw) = pat.strip_suffix("/**") {
        let prefix = prefix_raw.trim_end_matches('/');
        if norm == prefix || norm.starts_with(&format!("{}/", prefix)) {
            return true;
        }
    }
    if glob_match::glob_match(pat, norm) {
        return true;
    }
    let name = Path::new(norm)
        .file_name()
        .and_then(|s| s.to_str())
        .unwrap_or(norm);
    !pat.contains('/') && glob_match::glob_match(pat, name)
}

fn check_exam_gate(config: &Config, files: &[String], enforce: bool, json: bool) -> i32 {
    let locked = enforce
        || std::env::var("GUARD_BUILDER_LOCK").ok().as_deref() == Some("1");
    let fallback: Vec<String> = vec![
        ".verify/pass.json".to_string(),
        ".verify/**".to_string(),
        "REVIEW.md".to_string(),
        ".agents/skills/verify-*/**".to_string(),
        ".claude/skills/verify-*/**".to_string(),
        ".opencode/skills/verify-*/**".to_string(),
    ];
    let patterns = if config.exam_files.is_empty() {
        &fallback
    } else {
        &config.exam_files
    };

    let targets: Vec<String> = if !files.is_empty() {
        files
            .iter()
            .map(|f| f.trim().trim_start_matches("./").to_string())
            .filter(|f| !f.is_empty())
            .collect()
    } else {
        match Command::new("git")
            .args(["diff", "--cached", "--name-only"])
            .output()
        {
            Ok(out) if out.status.success() => String::from_utf8_lossy(&out.stdout)
                .lines()
                .map(|ln| ln.trim().trim_start_matches("./").to_string())
                .filter(|ln| !ln.is_empty())
                .collect(),
            _ => Vec::new(),
        }
    };

    let matched: Vec<String> = targets
        .into_iter()
        .filter(|f| patterns.iter().any(|p| matches_exam_pattern(f, p)))
        .collect();
    let allowed = !locked || matched.is_empty();
    let reason = if !allowed {
        let r = format!(
            "builder lock prevents modifying verification exam files: {}",
            matched.join(", ")
        );
        append_audit("deny", "exam", "check-exam", &r);
        r
    } else if !matched.is_empty() {
        format!(
            "exam files matched (builder lock inactive): {}",
            matched.join(", ")
        )
    } else {
        "no verification exam files modified".to_string()
    };

    if json {
        println!(
            "{}",
            serde_json::json!({
                "command": "check-exam",
                "allowed": allowed,
                "locked": locked,
                "matched": matched,
                "reason": reason
            })
        );
    } else if allowed {
        println!("✅ [guard-hooks] {}", reason);
    } else {
        eprintln!("🛑 [guard-hooks] {}", reason);
    }
    if allowed { 0 } else { 1 }
}

fn install_git_hook(comments: bool, stamp: bool) -> i32 {
    let hooks_dir = Path::new(".git/hooks");
    if !hooks_dir.is_dir() {
        eprintln!("[guard-hooks] Error: current directory is not a git repository.");
        return 1;
    }

    let pre_commit_file = hooks_dir.join("pre-commit");
    let audit_line = if comments {
        "guard-hooks check-comments"
    } else {
        "guard-hooks check-staged"
    };
    let hook_script = format!(
        r#"#!/usr/bin/env bash
set -eo pipefail

echo "🔒 [guard-hooks] Running pre-commit deterministic audit..."
{}
"#,
        audit_line
    );

    if pre_commit_file.exists() {
        match fs::read_to_string(&pre_commit_file) {
            Ok(existing) if existing != hook_script => {
                eprintln!(
                    "[guard-hooks] Error: refusing to overwrite existing hook {}: its content differs from the hook guard-hooks would install. Inspect or remove it manually, then re-run install-git-hook.",
                    pre_commit_file.display()
                );
                return 1;
            }
            Ok(_) => {}
            Err(e) => {
                eprintln!(
                    "[guard-hooks] Error: refusing to overwrite existing hook {}: could not read it ({}). Inspect or remove it manually, then re-run install-git-hook.",
                    pre_commit_file.display(),
                    e
                );
                return 1;
            }
        }
    }

    if let Err(e) = fs::write(&pre_commit_file, &hook_script) {
        eprintln!("[guard-hooks] Failed to write hook: {}", e);
        return 1;
    }

    let mut perms = fs::metadata(&pre_commit_file)
        .and_then(|m| Ok(m.permissions()))
        .unwrap_or_else(|_| fs::Permissions::from_mode(0o755));
    perms.set_mode(0o755);
    let _ = fs::set_permissions(&pre_commit_file, perms);

    println!(
        "[guard-hooks] Successfully installed pre-commit hook at {}",
        pre_commit_file.display()
    );

    if stamp {
        let commit_msg_file = hooks_dir.join("commit-msg");
        let msg_script = "#!/usr/bin/env bash\nset -eo pipefail\nguard-hooks check-stamp --file \"$1\"\n";
        if commit_msg_file.exists() {
            match fs::read_to_string(&commit_msg_file) {
                Ok(existing) if existing != msg_script => {
                    eprintln!(
                        "[guard-hooks] Error: refusing to overwrite existing hook {}: its content differs from the hook guard-hooks would install. Inspect or remove it manually, then re-run install-git-hook.",
                        commit_msg_file.display()
                    );
                    return 1;
                }
                Ok(_) => {}
                Err(e) => {
                    eprintln!(
                        "[guard-hooks] Error: refusing to overwrite existing hook {}: could not read it ({}). Inspect or remove it manually, then re-run install-git-hook.",
                        commit_msg_file.display(),
                        e
                    );
                    return 1;
                }
            }
        }
        if let Err(e) = fs::write(&commit_msg_file, msg_script) {
            eprintln!("[guard-hooks] Failed to write commit-msg hook: {}", e);
            return 1;
        }
        let mut mperms = fs::metadata(&commit_msg_file)
            .and_then(|m| Ok(m.permissions()))
            .unwrap_or_else(|_| fs::Permissions::from_mode(0o755));
        mperms.set_mode(0o755);
        let _ = fs::set_permissions(&commit_msg_file, mperms);
        println!(
            "[guard-hooks] Successfully installed commit-msg hook at {}",
            commit_msg_file.display()
        );
    }
    0
}

#[derive(Parser)]
#[command(name = "guard-hooks", version = "0.1.0", about = "Deterministic Guard Hooks (Kem Glitch Architecture)")]
struct Cli {
    #[command(subcommand)]
    command: Commands,
}

#[derive(Subcommand)]
enum Commands {
    #[command(about = "Check command or file action against deterministic guardrails")]
    Check {
        #[arg(help = "Shell command to validate")]
        command: String,
    },
    #[command(about = "Check file action safety (delete/overwrite)")]
    CheckFile {
        #[arg(help = "Action type (delete, overwrite, truncate)")]
        action: String,
        #[arg(help = "Target file path")]
        file: String,
    },
    #[command(about = "Wrap and execute command with pre-execution safety gate")]
    Wrap {
        #[arg(trailing_var_arg = true, allow_hyphen_values = true, required = true, help = "Command to safely execute")]
        command: Vec<String>,
    },
    #[command(about = "Bypass the rule-5 default-deny with an operator reason")]
    Allow {
        #[arg(long, value_name = "TEXT", required = true, help = "Why this command may run")]
        reason: String,
        #[arg(trailing_var_arg = true, allow_hyphen_values = true, required = true, help = "Command to run under the bypass gate")]
        command: Vec<String>,
    },
    #[command(about = "Add file to protected targets in current repo")]
    Protect {
        #[arg(help = "Filename or pattern to lock (e.g. KeepMD, *.key)")]
        file: String,
    },
    #[command(about = "Audit git staged files and diffs for protected files and leaks")]
    CheckStaged,
    #[command(
        about = "Reject added comments that carry no information (diff comment gate)",
        long_about = "Scan added (`+`) body lines of a unified diff for comment lines that carry no information. Default input is `git diff --cached -U3`. A comment line that is not on the keep-list (SPDX/License/Copyright, tool directives, shebang) and is not a doc comment guarding an exported or public definition is a violation. Exit 1 on violations, 0 when clean."
    )]
    CheckComments {
        #[arg(
            long,
            value_name = "FILE",
            help = "Read a saved unified diff instead of `git diff --cached -U3`"
        )]
        diff: Option<PathBuf>,
        #[arg(long, help = "Emit a machine-readable JSON summary")]
        json: bool,
    },
    #[command(about = "Check commit message Verified-by trailer")]
    CheckStamp {
        #[arg(long, value_name = "FILE")]
        file: Option<PathBuf>,
        #[arg(long, value_name = "TEXT")]
        message: Option<String>,
        #[arg(long, value_name = "MODE")]
        mode: Option<String>,
        #[arg(long)]
        allow_none: bool,
        #[arg(long, value_name = "N")]
        escape_after: Option<usize>,
        #[arg(long, value_name = "FILE")]
        state_file: Option<PathBuf>,
        #[arg(long, value_name = "ID")]
        session: Option<String>,
        #[arg(long)]
        json: bool,
    },
    #[command(about = "Block edits to verification exam files when builder lock is enforced")]
    CheckExam {
        #[arg(long, value_name = "PATH")]
        file: Vec<String>,
        #[arg(long)]
        enforce: bool,
        #[arg(long)]
        json: bool,
    },
    #[command(about = "Install pre-commit and optional commit-msg hooks in current git repository")]
    InstallGitHook {
        #[arg(
            long,
            help = "Also gate added comments: the hook runs `guard-hooks check-comments`"
        )]
        comments: bool,
        #[arg(
            long,
            help = "Also install commit-msg hook running `guard-hooks check-stamp`"
        )]
        stamp: bool,
    },
}

fn main() -> ExitCode {
    let cli = Cli::parse();
    let config = load_config();

    match cli.command {
        Commands::Check { command } => match check_command(&command, &config) {
            Ok(()) => {
                println!("✅ [guard-hooks] Command permitted.");
                ExitCode::SUCCESS
            }
            Err(msg) => {
                eprintln!("{}", msg);
                ExitCode::FAILURE
            }
        },
        Commands::CheckFile { action, file } => match check_file_action(&action, &file, &config) {
            Ok(()) => {
                println!("✅ [guard-hooks] Action '{}' permitted on {}.", action, file);
                ExitCode::SUCCESS
            }
            Err(msg) => {
                eprintln!("{}", msg);
                ExitCode::FAILURE
            }
        },
        Commands::Wrap { command } => {
            let code = wrap_execution(&command, &config);
            if code == 0 {
                ExitCode::SUCCESS
            } else {
                ExitCode::from(code as u8)
            }
        }
        Commands::Allow { reason, command } => {
            let code = allow_execution(&reason, &command, &config);
            if code == 0 {
                ExitCode::SUCCESS
            } else {
                ExitCode::from(code as u8)
            }
        }
        Commands::Protect { file } => {
            protect_file(&file);
            ExitCode::SUCCESS
        }
        Commands::CheckStaged => {
            let code = check_staged_git(&config);
            if code == 0 {
                ExitCode::SUCCESS
            } else {
                ExitCode::from(code as u8)
            }
        }
        Commands::CheckComments { diff, json } => {
            let code = check_comments_gate(&config, diff.as_deref(), json);
            if code == 0 {
                ExitCode::SUCCESS
            } else {
                ExitCode::from(code as u8)
            }
        }
        Commands::CheckStamp {
            file,
            message,
            mode,
            allow_none,
            escape_after,
            state_file,
            session,
            json,
        } => {
            let code = check_stamp_gate(
                &config,
                file.as_deref(),
                message.as_deref(),
                mode.as_deref(),
                allow_none,
                escape_after,
                state_file.as_deref(),
                session.as_deref(),
                json,
            );
            if code == 0 {
                ExitCode::SUCCESS
            } else {
                ExitCode::from(code as u8)
            }
        }
        Commands::CheckExam { file, enforce, json } => {
            let code = check_exam_gate(&config, &file, enforce, json);
            if code == 0 {
                ExitCode::SUCCESS
            } else {
                ExitCode::from(code as u8)
            }
        }
        Commands::InstallGitHook { comments, stamp } => {
            let code = install_git_hook(comments, stamp);
            if code == 0 {
                ExitCode::SUCCESS
            } else {
                ExitCode::from(code as u8)
            }
        }
    }
}
