import assert from "node:assert/strict";
import test from "node:test";
import { readJson, responseShapes } from "../src/responses.js";

test("malformed successful responses surface a recoverable error", async () => {
  for (const response of [new Response("not JSON"), Response.json({ items: null, total: 1 })]) {
    await assert.rejects(readJson(response, responseShapes.findings), /invalid response/);
  }
});

test("server validation messages survive and malformed errors get a generic message", async () => {
  await assert.rejects(readJson(Response.json({ detail: [{ msg: "Amount required" }] }, { status: 422 })), /Amount required/);
  await assert.rejects(readJson(Response.json({ detail: [null] }, { status: 503 })), /503/);
});

test("audit restoration can distinguish a missing audit from a retryable service error", async () => {
  for (const status of [404, 503]) {
    await assert.rejects(readJson(Response.json({ detail: "Unavailable" }, { status })),
      (error) => error.status === status && error.message === "Unavailable");
  }
});

test("assistant accepts an empty draft and rejects references without evidence", async () => {
  assert.equal(await readJson(Response.json(null), responseShapes.assistant), null);
  const draft = {
    status: "pending_review", evidence: {}, executive_summary: ["missing"], financial_summary: [],
    risk_findings: [], limitations: [], recommendations: [],
  };
  await assert.rejects(readJson(Response.json(draft), responseShapes.assistant), /invalid response/);
});
