import assert from "node:assert/strict";
import http from "node:http";
import { test } from "node:test";
import { createModelRuntime, DEFAULT_IMAGE_URL, MAX_CONCURRENT_MODEL_CALLS } from "../lib/models.mjs";

const reply = (response, status, payload) => {
  response.writeHead(status, { "content-type": "application/json" });
  response.end(JSON.stringify(payload));
};

async function mockServer(t, initial = {}) {
  const state = { model: "h2o-lightning-4b", status: 200, delayMs: 0, answer: null, bodies: [], inflight: 0, peak: 0, ...initial };
  const server = http.createServer(async (request, response) => {
    const chunks = [];
    for await (const chunk of request) chunks.push(chunk);
    const raw = Buffer.concat(chunks).toString("utf8");
    if (request.url === "/v1/models") return reply(response, 200, { data: [{ id: state.model }] });
    state.inflight += 1;
    state.peak = Math.max(state.peak, state.inflight);
    const body = raw ? JSON.parse(raw) : {};
    state.bodies.push(body);
    if (state.delayMs) await new Promise((resolve) => setTimeout(resolve, state.delayMs));
    state.inflight -= 1;
    if (request.url === "/v1/images/generations") return reply(response, 200, { data: [{ b64_json: "aW1n", mime_type: "image/png" }] });
    if (state.status !== 200) return reply(response, state.status, { error: "boom" });
    reply(response, 200, typeof state.answer === "function" ? state.answer(body) : state.answer);
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => new Promise((resolve) => server.close(resolve)));
  return { url: `http://127.0.0.1:${server.address().port}`, state };
}

const runtimeFor = (url, extra = {}) => createModelRuntime({ decisionUrl: url, decisionAuxUrl: url, llmUrl: url, llmAuxUrl: url, imageUrl: "", ...extra });
const classifier = (models) => models.getModelOfType("classifier", "local", "h2o-lightning-4b");
const boolQuestion = { type: "bool", instructions: "Is this urgent?", criteria: { true: "blocking", false: "fine" } };

test("catalog resolves the pinned local entries without an image slot", () => {
  const runtime = createModelRuntime({ decisionUrl: "http://127.0.0.1:1", imageUrl: "" });
  const model = runtime.getModelOfType("classifier", "local", "h2o-lightning-4b");
  assert.equal(model.name, "H2O Lightning 4B");
  assert.equal(model.api, "systemone");
  assert.equal(model.url, "http://127.0.0.1:1");
  assert.deepEqual(model.input, ["text", "image"]);
  assert.deepEqual(runtime.getModelsOfType("image"), []);
  assert.deepEqual(runtime.getModelsOfType("chat").map((entry) => entry.id), ["primary", "aux"]);
  assert.equal(typeof DEFAULT_IMAGE_URL, "string");
  assert.throws(() => runtime.getModelsOfType("audio"), /Unknown model type/);
  assert.throws(() => runtime.getModelOfType("classifier", "local"), /three strings/);
});

test("classify translates bool questions to noul and normalizes the answer back", async (t) => {
  const { url, state } = await mockServer(t, { answer: { answers: { urgent: { type: "noul", noul: 0.82 } } } });
  const models = runtimeFor(url);
  const result = await models.classify(classifier(models), { state: { message: "the page is broken" }, questions: { urgent: boolQuestion } });
  assert.equal(result.stopReason, "stop");
  assert.equal(result.provider, "local");
  assert.equal(result.model, "h2o-lightning-4b");
  assert.deepEqual(result.answers.urgent, { type: "bool", probability: 0.82 });
  const body = state.bodies.at(-1);
  assert.equal(body.model, "h2o-lightning-4b");
  assert.equal(body.questions.urgent.type, "noul");
  assert.equal(body.questions.urgent.instructions, "Is this urgent?");
  assert.equal(body.state.context, JSON.stringify({ message: "the page is broken" }));
  assert.equal(body.images, undefined);
});

test("classify passes choice questions and their probabilities through", async (t) => {
  const { url, state } = await mockServer(t, {
    answer: { answers: { sentiment: { type: "choice", choice: "positive", probabilities: { positive: 0.7, negative: 0.3 }, confidence: 0.7 } } },
  });
  const models = runtimeFor(url);
  const criteria = { positive: "Satisfied", negative: "Unhappy" };
  const result = await models.classify(classifier(models), { state: {}, questions: { sentiment: { type: "choice", instructions: "How do they feel?", criteria } } });
  assert.deepEqual(result.answers.sentiment, { type: "choice", choice: "positive", probabilities: { positive: 0.7, negative: 0.3 }, confidence: 0.7 });
  assert.equal(state.bodies.at(-1).questions.sentiment.type, "choice");
  assert.deepEqual(state.bodies.at(-1).questions.sentiment.criteria, criteria);
});

test("classify passes score questions and the expected level through", async (t) => {
  const { url, state } = await mockServer(t, { answer: { answers: { urgency: { type: "score", score: 1.5, confidence: 0.44 } } } });
  const models = runtimeFor(url);
  const criteria = ["no reply needed", "reply this week", "reply today"];
  const result = await models.classify(classifier(models), { state: {}, questions: { urgency: { type: "score", instructions: "How urgent?", criteria } } });
  assert.deepEqual(result.answers.urgency, { type: "score", score: 1.5, confidence: 0.44 });
  assert.deepEqual(state.bodies.at(-1).questions.urgency.criteria, criteria);
});

test("classify sends images as data URLs for an h2o backend", async (t) => {
  const { url, state } = await mockServer(t, { answer: { answers: { broken: { type: "noul", noul: 0.9 } } } });
  const models = runtimeFor(url);
  const image = { type: "image", data: "QUJD", mimeType: "image/png" };
  const result = await models.classify(classifier(models), { state: {}, images: [image], questions: { broken: { ...boolQuestion, instructions: "Broken layout?" } } });
  assert.equal(result.stopReason, "stop");
  assert.deepEqual(state.bodies.at(-1).images, ["data:image/png;base64,QUJD"]);
});

test("classify folds images inline for a valen backend", async (t) => {
  const { url, state } = await mockServer(t, { model: "valen-decision-1.5", answer: { answers: { broken: { type: "noul", noul: 0.1 } } } });
  const models = runtimeFor(url);
  const image = { type: "image", data: "QUJD", mimeType: "image/jpeg" };
  const result = await models.classify(classifier(models), { state: { note: "shot" }, images: [image], questions: { broken: boolQuestion } });
  assert.equal(result.stopReason, "stop");
  const body = state.bodies.at(-1);
  assert.equal(body.images, undefined);
  const content = body.state.messages[0].content;
  assert.deepEqual(content[0], { type: "image_url", image_url: { url: "data:image/jpeg;base64,QUJD" } });
  assert.deepEqual(content[1], { type: "text", text: JSON.stringify({ note: "shot" }) });
});

test("classify never runs more than MAX_CONCURRENT_MODEL_CALLS at once", async (t) => {
  const { url, state } = await mockServer(t, {
    delayMs: 25,
    answer: (body) => ({ answers: Object.fromEntries(Object.keys(body.questions).map((id) => [id, { type: "noul", noul: 0.5 }])) }),
  });
  const models = runtimeFor(url);
  const model = classifier(models);
  const results = await Promise.all(
    Array.from({ length: 9 }, (_, index) => models.classify(model, { state: { index }, questions: { [`q${index}`]: boolQuestion } })),
  );
  assert.equal(MAX_CONCURRENT_MODEL_CALLS, 4);
  assert.ok(state.peak <= MAX_CONCURRENT_MODEL_CALLS, `peak in-flight ${state.peak} exceeded ${MAX_CONCURRENT_MODEL_CALLS}`);
  assert.ok(state.peak >= 2, `expected pipelined calls, peak was ${state.peak}`);
  assert.equal(state.bodies.length, 9);
  assert.deepEqual(results.map((result) => result.stopReason), Array(9).fill("stop"));
});

test("classify reports an HTTP 500 as an error result", async (t) => {
  const { url } = await mockServer(t, { status: 500 });
  const models = runtimeFor(url);
  const result = await models.classify(classifier(models), { state: {}, questions: { urgent: boolQuestion } });
  assert.equal(result.stopReason, "error");
  assert.deepEqual(result.answers, {});
  assert.match(result.errorMessage, /System One API error \(500\)/);
  assert.match(result.errorMessage, /boom/);
});

test("classify reports aborted calls as aborted", async (t) => {
  const { url } = await mockServer(t);
  const models = runtimeFor(url);
  const controller = new AbortController();
  controller.abort();
  const result = await models.classify(classifier(models), { state: {}, questions: { urgent: boolQuestion } }, { signal: controller.signal });
  assert.equal(result.stopReason, "aborted");
});

test("classify validates its arguments synchronously", async (t) => {
  const { url } = await mockServer(t);
  const models = runtimeFor(url, { models: [{ type: "classifier", provider: "local", id: "text-only", name: "Text Only", api: "systemone", input: ["text"], url }] });
  const model = classifier(models);
  assert.throws(() => models.classify(undefined, {}), /expects a classifier model as its first argument/);
  assert.throws(() => models.classify({ provider: "local", id: "nope" }, {}), /Unknown classifier model "local\/nope"/);
  assert.throws(() => models.classify({ provider: "local", id: "primary" }, {}), /is a chat model, not a classifier model/);
  assert.throws(() => models.classify(model, { state: {} }), /context\.questions/);
  assert.throws(() => models.classify(model, null), /expects a context object/);
  assert.throws(() => models.classify(model, {}), /context\.state must be an object/);
  assert.throws(() => models.classify(model, { state: {}, questions: { q: { type: "ranking", instructions: "x", criteria: [] } } }), /type must be "choice", "score", or "bool"/);
  assert.throws(() => models.classify(model, { state: {}, questions: { q: { type: "bool", instructions: "x", criteria: { true: "yes" } } } }), /is a "bool" question, so criteria must be \{ true: string, false: string \}/);
  assert.throws(() => models.classify(model, { state: {}, images: [{ type: "image", data: 1, mimeType: "image/png" }], questions: { q: boolQuestion } }), /context\.images\[0\] must be an image block/);
  assert.throws(() => models.classify(model, { state: {}, images: "nope", questions: { q: boolQuestion } }), /context\.images must be an array/);
  assert.throws(() => models.classify({ provider: "local", id: "text-only" }, { state: {}, images: [{ type: "image", data: "QUJD", mimeType: "image/png" }], questions: { q: boolQuestion } }), /does not accept image input/);
});

test("getAvailableOfType keeps only reachable endpoints", async (t) => {
  const { url } = await mockServer(t);
  const models = createModelRuntime({ decisionUrl: url, decisionAuxUrl: "http://127.0.0.1:1", llmUrl: url, llmAuxUrl: "http://127.0.0.1:1", imageUrl: "" });
  assert.deepEqual((await models.getAvailableOfType("classifier")).map((model) => model.id), ["h2o-lightning-4b"]);
  assert.deepEqual((await models.getAvailableOfType("chat")).map((model) => model.id), ["primary"]);
  assert.deepEqual(await models.getAvailableOfType("image"), []);
});

test("generateImages resolves the model before checking context and options, with no provider call", async () => {
  let fetchCalls = 0;
  const countingFetch = async () => { fetchCalls += 1; throw new Error("provider must not be called"); };
  const unconfigured = createModelRuntime({ imageUrl: "", fetchImpl: countingFetch });
  assert.throws(() => unconfigured.generateImages({ provider: "local", id: "local-image" }, { input: [{ type: "text", text: "a red fox" }] }), /Unknown image model "local\/local-image"/);
  assert.throws(() => unconfigured.generateImages(undefined, { input: [{ type: "text", text: "x" }] }), /expects an image model as its first argument, got undefined\. models\.getModelOfType\(\) returns undefined/);
  assert.equal(fetchCalls, 0);

  const models = createModelRuntime({ imageUrl: "http://127.0.0.1:1", fetchImpl: countingFetch });
  const imageModel = { provider: "local", id: "local-image" };
  assert.throws(() => models.generateImages({ provider: "local", id: "nope" }, { prompt: "x" }), /Unknown image model "local\/nope"/);
  assert.throws(() => models.generateImages(imageModel, { prompt: "x" }), /context\.input must be a non-empty array of blocks/);
  assert.throws(() => models.generateImages(imageModel, { input: [{ type: "text", text: "x" }] }, { apiKey: "secret" }), /does not accept options\.apiKey/);
  assert.throws(() => models.generateImages(imageModel, { input: [{ type: "text", text: "x" }] }, { aspectRatio: " " }), /options\.aspectRatio must be a non-empty string/);
  assert.equal(fetchCalls, 0);

  const classifiers = createModelRuntime({ decisionUrl: "http://127.0.0.1:1", fetchImpl: countingFetch });
  const model = classifiers.getModelOfType("classifier", "local", "h2o-lightning-4b");
  assert.throws(() => classifiers.classify({ provider: "local", id: "nope" }, null), /Unknown classifier model "local\/nope"/);
  assert.throws(() => classifiers.classify(model, null), /expects a context object as its second argument/);
  assert.equal(fetchCalls, 0);
});

test("generateImages reports an unconfigured image slot instead of calling out", async () => {
  const models = createModelRuntime({ imageUrl: "", models: [{ type: "image", provider: "local", id: "local-image", name: "Local Image Model", api: "images", input: ["text", "image"], url: "http://127.0.0.1:1" }] });
  const result = await models.generateImages({ provider: "local", id: "local-image" }, { input: [{ type: "text", text: "a red fox" }] });
  assert.equal(result.stopReason, "error");
  assert.deepEqual(result.output, []);
  assert.match(result.errorMessage, /No image-generation model configured/);
});

test("generateImages posts to the configured endpoint and returns image blocks", async (t) => {
  const { url, state } = await mockServer(t);
  const models = createModelRuntime({ imageUrl: url });
  const result = await models.generateImages({ provider: "local", id: "local-image" }, { input: [{ type: "text", text: "a red fox" }] }, { aspectRatio: "1:1" });
  assert.equal(result.stopReason, "stop");
  assert.deepEqual(result.output, [{ type: "image", data: "aW1n", mimeType: "image/png" }]);
  assert.equal(state.bodies.at(-1).prompt, "a red fox");
  assert.equal(state.bodies.at(-1).aspectRatio, "1:1");
});
