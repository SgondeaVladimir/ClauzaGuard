-- CreateEnum
CREATE TYPE "WorkspaceMode" AS ENUM ('CONSUMER', 'BUSINESS');

-- CreateEnum
CREATE TYPE "PolicyCategory" AS ENUM ('IT_SECURITY_POLICY', 'HR_INTERNAL_REGULATION', 'PRIVACY_GDPR_POLICY', 'PROCEDURE_SOP', 'INCIDENT_RUNBOOK', 'VENDOR_SUPPLY_CHAIN_POLICY', 'GENERAL_GOVERNANCE');

-- CreateEnum
CREATE TYPE "ComplianceFramework" AS ENUM ('NIS2_RO', 'ISO_27001_2022', 'GDPR_CORP', 'CODUL_MUNCII_RO', 'SOP_QUALITY');

-- CreateEnum
CREATE TYPE "PolicyFindingType" AS ENUM ('AMBIGUOUS_VAGUE', 'MISSING_OWNER', 'MISSING_SLA', 'UNVERIFIABLE_CONTROL', 'OUTDATED_REFERENCE', 'BROKEN_PROCESS_STEP', 'LEGAL_NON_COMPLIANCE', 'MISSING_METADATA');

-- CreateEnum
CREATE TYPE "FindingSeverity" AS ENUM ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW');

-- CreateEnum
CREATE TYPE "ControlCoverageStatus" AS ENUM ('COVERED', 'PARTIAL', 'MISSING', 'CONFLICTING');

-- AlterTable
ALTER TABLE "User" ADD COLUMN "preferredMode" "WorkspaceMode" NOT NULL DEFAULT 'CONSUMER';

-- CreateTable
CREATE TABLE "CorporateWorkspace" (
    "id" TEXT NOT NULL,
    "ownerId" TEXT NOT NULL,
    "name" TEXT NOT NULL,
    "industry" TEXT,
    "defaultFrameworks" "ComplianceFramework"[],
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "CorporateWorkspace_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "PolicyDocument" (
    "id" TEXT NOT NULL,
    "workspaceId" TEXT NOT NULL,
    "parentPolicyId" TEXT,
    "versionNumber" INTEGER NOT NULL DEFAULT 1,
    "title" TEXT NOT NULL,
    "category" "PolicyCategory" NOT NULL DEFAULT 'GENERAL_GOVERNANCE',
    "language" TEXT NOT NULL DEFAULT 'ro',
    "targetFrameworks" "ComplianceFramework"[],
    "status" "ScanStatus" NOT NULL DEFAULT 'QUEUED',
    "readinessScore" INTEGER,
    "complianceSubScore" INTEGER,
    "claritySubScore" INTEGER,
    "consistencySubScore" INTEGER,
    "governanceSubScore" INTEGER,
    "executiveSummary" TEXT,
    "metadataJson" JSONB,
    "sopFlowAuditJson" JSONB,
    "secretsRedactedCount" INTEGER NOT NULL DEFAULT 0,
    "fileStorageKey" TEXT,
    "errorMessage" TEXT,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "PolicyDocument_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "PolicyStatement" (
    "id" TEXT NOT NULL,
    "policyId" TEXT NOT NULL,
    "statementIndex" INTEGER NOT NULL,
    "sectionHeading" TEXT,
    "statementType" TEXT NOT NULL,
    "text" TEXT NOT NULL,
    "pageNumber" INTEGER,
    "boundingBoxJson" JSONB,
    "embedding" vector(1024) NOT NULL,

    CONSTRAINT "PolicyStatement_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "PolicyFinding" (
    "id" TEXT NOT NULL,
    "policyId" TEXT NOT NULL,
    "statementIndex" INTEGER,
    "sectionHeading" TEXT,
    "originalText" TEXT,
    "pageNumber" INTEGER,
    "boundingBoxJson" JSONB,
    "findingType" "PolicyFindingType" NOT NULL,
    "severity" "FindingSeverity" NOT NULL,
    "confidence" DOUBLE PRECISION NOT NULL,
    "issueTitle" TEXT NOT NULL,
    "explanation" TEXT NOT NULL,
    "auditImpact" TEXT NOT NULL,
    "suggestedRewrite" TEXT,
    "suggestedOwner" TEXT,
    "remediationEffort" TEXT,
    "citedControlCode" TEXT,

    CONSTRAINT "PolicyFinding_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ComplianceControl" (
    "id" TEXT NOT NULL,
    "framework" "ComplianceFramework" NOT NULL,
    "controlCode" TEXT NOT NULL,
    "title" TEXT NOT NULL,
    "category" TEXT NOT NULL,
    "language" TEXT NOT NULL DEFAULT 'ro',
    "requirementText" TEXT NOT NULL,
    "mandatoryCriteria" TEXT[],
    "statutoryReference" TEXT NOT NULL,
    "embedding" vector(1024) NOT NULL,

    CONSTRAINT "ComplianceControl_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ControlAssessment" (
    "id" TEXT NOT NULL,
    "policyId" TEXT NOT NULL,
    "controlId" TEXT NOT NULL,
    "status" "ControlCoverageStatus" NOT NULL,
    "matchedSection" TEXT,
    "matchedStatementIndex" INTEGER,
    "evidenceSnippet" TEXT,
    "gapExplanation" TEXT,
    "draftedClause" TEXT,

    CONSTRAINT "ControlAssessment_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "PolicyContradiction" (
    "id" TEXT NOT NULL,
    "workspaceId" TEXT NOT NULL,
    "sourcePolicyId" TEXT NOT NULL,
    "targetPolicyId" TEXT NOT NULL,
    "isCrossDocument" BOOLEAN NOT NULL DEFAULT false,
    "sourceSection" TEXT,
    "sourceExcerpt" TEXT NOT NULL,
    "targetSection" TEXT,
    "targetExcerpt" TEXT NOT NULL,
    "nliScore" DOUBLE PRECISION NOT NULL,
    "severity" "FindingSeverity" NOT NULL,
    "conflictSummary" TEXT NOT NULL,
    "recommendedFix" TEXT NOT NULL,
    "resolved" BOOLEAN NOT NULL DEFAULT false,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "PolicyContradiction_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE INDEX "CorporateWorkspace_ownerId_idx" ON "CorporateWorkspace"("ownerId");

-- CreateIndex
CREATE INDEX "PolicyDocument_workspaceId_createdAt_idx" ON "PolicyDocument"("workspaceId", "createdAt");

-- CreateIndex
CREATE INDEX "PolicyStatement_policyId_idx" ON "PolicyStatement"("policyId");

-- CreateIndex
CREATE INDEX "PolicyFinding_policyId_severity_idx" ON "PolicyFinding"("policyId", "severity");

-- CreateIndex
CREATE UNIQUE INDEX "ComplianceControl_controlCode_key" ON "ComplianceControl"("controlCode");

-- CreateIndex
CREATE INDEX "ComplianceControl_framework_idx" ON "ComplianceControl"("framework");

-- CreateIndex
CREATE INDEX "ControlAssessment_policyId_status_idx" ON "ControlAssessment"("policyId", "status");

-- CreateIndex
CREATE UNIQUE INDEX "ControlAssessment_policyId_controlId_key" ON "ControlAssessment"("policyId", "controlId");

-- CreateIndex
CREATE INDEX "PolicyContradiction_workspaceId_isCrossDocument_idx" ON "PolicyContradiction"("workspaceId", "isCrossDocument");

-- AddForeignKey
ALTER TABLE "CorporateWorkspace" ADD CONSTRAINT "CorporateWorkspace_ownerId_fkey" FOREIGN KEY ("ownerId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "PolicyDocument" ADD CONSTRAINT "PolicyDocument_workspaceId_fkey" FOREIGN KEY ("workspaceId") REFERENCES "CorporateWorkspace"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "PolicyDocument" ADD CONSTRAINT "PolicyDocument_parentPolicyId_fkey" FOREIGN KEY ("parentPolicyId") REFERENCES "PolicyDocument"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "PolicyStatement" ADD CONSTRAINT "PolicyStatement_policyId_fkey" FOREIGN KEY ("policyId") REFERENCES "PolicyDocument"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "PolicyFinding" ADD CONSTRAINT "PolicyFinding_policyId_fkey" FOREIGN KEY ("policyId") REFERENCES "PolicyDocument"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ControlAssessment" ADD CONSTRAINT "ControlAssessment_policyId_fkey" FOREIGN KEY ("policyId") REFERENCES "PolicyDocument"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ControlAssessment" ADD CONSTRAINT "ControlAssessment_controlId_fkey" FOREIGN KEY ("controlId") REFERENCES "ComplianceControl"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "PolicyContradiction" ADD CONSTRAINT "PolicyContradiction_workspaceId_fkey" FOREIGN KEY ("workspaceId") REFERENCES "CorporateWorkspace"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "PolicyContradiction" ADD CONSTRAINT "PolicyContradiction_sourcePolicyId_fkey" FOREIGN KEY ("sourcePolicyId") REFERENCES "PolicyDocument"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "PolicyContradiction" ADD CONSTRAINT "PolicyContradiction_targetPolicyId_fkey" FOREIGN KEY ("targetPolicyId") REFERENCES "PolicyDocument"("id") ON DELETE CASCADE ON UPDATE CASCADE;
