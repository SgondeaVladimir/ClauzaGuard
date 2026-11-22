import { headers } from "next/headers";
import { NextRequest, NextResponse } from "next/server";
import { auth } from "@/lib/auth";
import { prisma } from "@/lib/prisma";

export interface ExtensionAuthUser {
  id: string;
  email: string;
  name: string | null;
}

export function buildExtensionCorsHeaders(
  request: NextRequest,
): Record<string, string> {
  const origin = request.headers.get("origin") ?? "";
  const isAllowed =
    origin.startsWith("chrome-extension://") ||
    origin === "http://localhost:3000" ||
    origin === "http://127.0.0.1:3000";

  if (!isAllowed) {
    return {};
  }

  return {
    "Access-Control-Allow-Origin": origin,
    "Access-Control-Allow-Credentials": "true",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Authorization",
    Vary: "Origin",
  };
}

export function extensionOptionsResponse(request: NextRequest): NextResponse {
  return new NextResponse(null, {
    status: 204,
    headers: buildExtensionCorsHeaders(request),
  });
}

/**
 * Authenticate a Chrome Extension request via either:
 * 1. BetterAuth session cookie (sent via credentials: "include"), OR
 * 2. Authorization: Bearer <session-token> header (validated against Prisma Session table)
 */
export async function authenticateExtensionRequest(
  request: NextRequest,
): Promise<ExtensionAuthUser | null> {
  // 1. Try BetterAuth cookie session
  try {
    const session = await auth.api.getSession({ headers: await headers() });
    if (session?.user) {
      return {
        id: session.user.id,
        email: session.user.email,
        name: session.user.name ?? null,
      };
    }
  } catch {
    // Fall through to Bearer token check
  }

  // 2. Try Authorization: Bearer <token>
  const authHeader = request.headers.get("authorization") ?? "";
  if (authHeader.toLowerCase().startsWith("bearer ")) {
    const token = authHeader.slice(7).trim();
    if (token) {
      const dbSession = await prisma.session.findUnique({
        where: { token },
        include: {
          user: { select: { id: true, email: true, name: true } },
        },
      });
      if (dbSession && dbSession.expiresAt > new Date()) {
        return dbSession.user;
      }
    }
  }

  return null;
}
