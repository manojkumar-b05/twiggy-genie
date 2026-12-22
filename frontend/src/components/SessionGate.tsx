"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { ArrowRight, ShieldCheck } from "lucide-react";
import { useSession } from "@/components/providers";
import { EmptyState, Spinner } from "@/components/ui";

/** Shows a loading state, then either the page or a friendly "start a session" panel. */
export function SessionGate({ children }: { children: ReactNode }) {
  const { ready, token } = useSession();
  if (!ready) {
    return (
      <div className="flex items-center justify-center gap-2 py-24 text-sm text-cocoa">
        <Spinner /> Loading your session…
      </div>
    );
  }
  if (!token) {
    return (
      <EmptyState
        icon={<ShieldCheck className="h-6 w-6" />}
        title="Start a quick session"
        action={
          <Link href="/onboarding" className="btn-accent">
            Set up your taste profile <ArrowRight className="h-4 w-4" aria-hidden />
          </Link>
        }
      >
        No sign-up is needed. Pick your diet, city and allergens, and we create a private guest session with its own
        bearer token for the app and the MCP server.
      </EmptyState>
    );
  }
  return <>{children}</>;
}
