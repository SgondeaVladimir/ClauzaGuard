-- CreateExtension
CREATE EXTENSION IF NOT EXISTS "vector";

-- CreateEnum
CREATE TYPE "ContractSource" AS ENUM ('PDF_UPLOAD', 'IMAGE_UPLOAD', 'EXTENSION_WEB', 'PASTE_TEXT');

-- CreateEnum
CREATE TYPE "ContractType" AS ENUM ('RENTAL_LEASE', 'TERMS_OF_SERVICE', 'GYM_SUBSCRIPTION', 'TELECOM', 'EMPLOYMENT', 'INSURANCE', 'OTHER');

-- CreateEnum
CREATE TYPE "ScanStatus" AS ENUM ('QUEUED', 'PARSING_OCR', 'CLASSIFYING', 'RETRIEVING_LAW', 'SYNTHESIZING', 'COMPLETED', 'FAILED');

-- CreateEnum
CREATE TYPE "RiskSeverity" AS ENUM ('SAFE', 'CAUTION', 'ABUSIVE');

-- CreateTable
CREATE TABLE "User" (
    "id" TEXT NOT NULL,
    "email" TEXT NOT NULL,
    "name" TEXT,
    "emailVerified" BOOLEAN NOT NULL DEFAULT false,
    "image" TEXT,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "User_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Session" (
    "id" TEXT NOT NULL,
    "expiresAt" TIMESTAMP(3) NOT NULL,
    "token" TEXT NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,
    "ipAddress" TEXT,
    "userAgent" TEXT,
    "userId" TEXT NOT NULL,

    CONSTRAINT "Session_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Account" (
    "id" TEXT NOT NULL,
    "accountId" TEXT NOT NULL,
    "providerId" TEXT NOT NULL,
    "userId" TEXT NOT NULL,
    "accessToken" TEXT,
    "refreshToken" TEXT,
    "idToken" TEXT,
    "accessTokenExpiresAt" TIMESTAMP(3),
    "refreshTokenExpiresAt" TIMESTAMP(3),
    "scope" TEXT,
    "password" TEXT,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "Account_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Verification" (
    "id" TEXT NOT NULL,
    "identifier" TEXT NOT NULL,
    "value" TEXT NOT NULL,
    "expiresAt" TIMESTAMP(3) NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "Verification_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Document" (
    "id" TEXT NOT NULL,
    "userId" TEXT NOT NULL,
    "title" TEXT NOT NULL,
    "source" "ContractSource" NOT NULL,
    "sourceUrl" TEXT,
    "contractType" "ContractType" NOT NULL DEFAULT 'OTHER',
    "language" TEXT NOT NULL DEFAULT 'ro',
    "status" "ScanStatus" NOT NULL DEFAULT 'QUEUED',
    "riskScore" INTEGER,
    "executiveSummary" TEXT,
    "totalClauses" INTEGER NOT NULL DEFAULT 0,
    "abusiveCount" INTEGER NOT NULL DEFAULT 0,
    "cautionCount" INTEGER NOT NULL DEFAULT 0,
    "piiRedactedCount" INTEGER NOT NULL DEFAULT 0,
    "fileStorageKey" TEXT,
    "errorMessage" TEXT,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "Document_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ClauseFinding" (
    "id" TEXT NOT NULL,
    "documentId" TEXT NOT NULL,
    "clauseIndex" INTEGER NOT NULL,
    "sectionHeading" TEXT,
    "originalText" TEXT NOT NULL,
    "pageNumber" INTEGER,
    "boundingBoxJson" JSONB,
    "severity" "RiskSeverity" NOT NULL,
    "classifierConfidence" DOUBLE PRECISION NOT NULL,
    "trapCategories" TEXT[],
    "plainExplanation" TEXT,
    "consumerImpact" TEXT,
    "suggestedRewrite" TEXT,
    "citedLawsJson" JSONB,

    CONSTRAINT "ClauseFinding_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "LegalStatuteChunk" (
    "id" TEXT NOT NULL,
    "statuteCode" TEXT NOT NULL,
    "statuteTitle" TEXT NOT NULL,
    "jurisdiction" TEXT NOT NULL,
    "articleNumber" TEXT NOT NULL,
    "contractScope" TEXT[],
    "language" TEXT NOT NULL,
    "content" TEXT NOT NULL,
    "embedding" vector(1024) NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "LegalStatuteChunk_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ActionDraft" (
    "id" TEXT NOT NULL,
    "documentId" TEXT NOT NULL,
    "draftType" TEXT NOT NULL,
    "language" TEXT NOT NULL DEFAULT 'ro',
    "subjectLine" TEXT NOT NULL,
    "bodyText" TEXT NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "ActionDraft_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE UNIQUE INDEX "User_email_key" ON "User"("email");

-- CreateIndex
CREATE UNIQUE INDEX "Session_token_key" ON "Session"("token");

-- CreateIndex
CREATE INDEX "Session_userId_idx" ON "Session"("userId");

-- CreateIndex
CREATE INDEX "Account_userId_idx" ON "Account"("userId");

-- CreateIndex
CREATE INDEX "Verification_identifier_idx" ON "Verification"("identifier");

-- CreateIndex
CREATE INDEX "Document_userId_createdAt_idx" ON "Document"("userId", "createdAt");

-- CreateIndex
CREATE INDEX "ClauseFinding_documentId_severity_idx" ON "ClauseFinding"("documentId", "severity");

-- CreateIndex
CREATE INDEX "LegalStatuteChunk_statuteCode_jurisdiction_idx" ON "LegalStatuteChunk"("statuteCode", "jurisdiction");

-- AddForeignKey
ALTER TABLE "Session" ADD CONSTRAINT "Session_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Account" ADD CONSTRAINT "Account_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Document" ADD CONSTRAINT "Document_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ClauseFinding" ADD CONSTRAINT "ClauseFinding_documentId_fkey" FOREIGN KEY ("documentId") REFERENCES "Document"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ActionDraft" ADD CONSTRAINT "ActionDraft_documentId_fkey" FOREIGN KEY ("documentId") REFERENCES "Document"("id") ON DELETE CASCADE ON UPDATE CASCADE;
