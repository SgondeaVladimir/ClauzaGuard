import assert from "node:assert/strict";
import test from "node:test";
import {
  BUSINESS_AUDIT_DISCLAIMER,
  COMPLIANCE_FRAMEWORKS,
  CreateWorkspaceRequestSchema,
  getReadinessBand,
  toAppMode,
  toWorkspaceMode,
} from "../dist/business.js";

test("mode converters map cleanly between WorkspaceMode and AppMode", () => {
  assert.equal(toAppMode("BUSINESS"), "business");
  assert.equal(toAppMode("CONSUMER"), "consumer");
  assert.equal(toAppMode(null), "consumer");

  assert.equal(toWorkspaceMode("business"), "BUSINESS");
  assert.equal(toWorkspaceMode("consumer"), "CONSUMER");
  assert.equal(toWorkspaceMode(undefined), "CONSUMER");
});

test("getReadinessBand treats higher scores as better (Audit Ready >= 80)", () => {
  assert.equal(getReadinessBand(92), "AUDIT_READY");
  assert.equal(getReadinessBand(80), "AUDIT_READY");
  assert.equal(getReadinessBand(65), "MODERATE_GAPS");
  assert.equal(getReadinessBand(42), "CRITICAL_GAPS");
});

test("CreateWorkspaceRequestSchema validates frameworks and applies defaults", () => {
  const valid = CreateWorkspaceRequestSchema.parse({
    name: "Acme SRL — IT & Compliance",
    industry: "IT",
  });
  assert.equal(valid.name, "Acme SRL — IT & Compliance");
  assert.deepEqual(valid.defaultFrameworks, ["NIS2_RO", "ISO_27001_2022"]);

  assert.throws(() =>
    CreateWorkspaceRequestSchema.parse({
      name: "A",
      defaultFrameworks: [],
    }),
  );

  assert.ok(COMPLIANCE_FRAMEWORKS.includes("NIS2_RO"));
  assert.ok(COMPLIANCE_FRAMEWORKS.includes("CODUL_MUNCII_RO"));
  assert.ok(BUSINESS_AUDIT_DISCLAIMER.ro.includes("ISO/DNSC"));
  assert.ok(BUSINESS_AUDIT_DISCLAIMER.en.includes("ISO/DNSC"));
});
