"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { CircleAlert, Lock, Plus, Send, Sparkles, Square, Trash2, UtensilsCrossed } from "lucide-react";
import { ChatCards, ToolTrace } from "@/components/ChatCards";
import { useSession } from "@/components/providers";
import { SessionGate } from "@/components/SessionGate";
import { Notice, Spinner, cx } from "@/components/ui";
import { api, ApiError, CHAT_CONV_KEY, errorText } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { streamChat } from "@/lib/sse";
import type { AiStatus, Card, ChatMessage, ChatUsage, ConversationSummary, TraceStep } from "@/lib/types";

const SUGGESTIONS = [
  "Jain lunch in Mumbai under ₹300",
  "Something spicy and vegetarian, no peanuts, under ₹300",
  "Two masala dosas, please",
  "Track my last order",
];

/* ------------------------------------------------------------------ */
/* Tiny safe markdown renderer: paragraphs, bullets, **bold**          */
/* ------------------------------------------------------------------ */
function inline(text: string, keyPrefix: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, i) =>
    part.startsWith("**") && part.endsWith("**") && part.length > 4 ? (
      <strong key={`${keyPrefix}-${i}`} className="font-semibold text-espresso">
        {part.slice(2, -2)}
      </strong>
    ) : (
      <span key={`${keyPrefix}-${i}`}>{part}</span>
    ),
  );
}

function RichText({ text }: { text: string }) {
  const lines = text.replace(/\r/g, "").split("\n");
  const blocks: ReactNode[] = [];
  let list: string[] = [];
  const flush = () => {
    if (!list.length) return;
    const key = `ul-${blocks.length}`;
    blocks.push(
      <ul key={key} className="my-1.5 list-disc space-y-1 pl-5 marker:text-saffron">
        {list.map((li, i) => (
          <li key={`${key}-${i}`}>{inline(li, `${key}-${i}`)}</li>
        ))}
      </ul>,
    );
    list = [];
  };
  lines.forEach((raw, idx) => {
    const line = raw.trimEnd();
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/);
    if (bullet) {
      list.push(bullet[1]);
      return;
    }
    flush();
    if (!line.trim()) return;
    const heading = line.match(/^#{1,4}\s+(.*)$/);
    if (heading) {
      blocks.push(
        <p key={`h-${idx}`} className="mt-2 font-semibold text-espresso first:mt-0">
          {inline(heading[1], `h-${idx}`)}
        </p>,
      );
      return;
    }
    blocks.push(
      <p key={`p-${idx}`} className="my-1 first:mt-0 last:mb-0">
        {inline(line, `p-${idx}`)}
      </p>,
    );
  });
  flush();
  return <div className="text-sm leading-relaxed text-espresso">{blocks}</div>;
}

/* ------------------------------------------------------------------ */
/* AI configuration panel (shown when no LLM key is configured)        */
/* ------------------------------------------------------------------ */
function AiSetupPanel({ status }: { status: AiStatus | null }) {
  const message =
    status?.message ||
    "The Genie AI is not configured on this backend yet. Add LLM_PROVIDER, LLM_API_KEY and LLM_MODEL to backend/.env, then restart the API.";
  return (
    <div className="rounded-2xl border border-amber-300 bg-amber-50/80 p-4 sm:p-5">
      <div className="flex items-start gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-amber-200/70 text-amber-900">
          <Lock className="h-5 w-5" aria-hidden />
        </span>
        <div className="min-w-0">
          <h2 className="font-display text-xl font-semibold text-espresso">Genie AI is not configured on this backend</h2>
          <p className="mt-1 text-sm leading-relaxed text-amber-950">{message}</p>
          {status?.missing?.length ? (
            <p className="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-amber-950">
              Missing:
              {status.missing.map((m) => (
                <code key={m} className="rounded bg-white/80 px-1.5 py-0.5 font-mono text-[11px]">
                  {m}
                </code>
              ))}
            </p>
          ) : null}
          <p className="mt-2 text-xs leading-relaxed text-amber-950/85">
            Set <code className="rounded bg-white/80 px-1 py-0.5 font-mono">LLM_PROVIDER</code>,{" "}
            <code className="rounded bg-white/80 px-1 py-0.5 font-mono">LLM_API_KEY</code> and{" "}
            <code className="rounded bg-white/80 px-1 py-0.5 font-mono">LLM_MODEL</code> in{" "}
            <code className="rounded bg-white/80 px-1 py-0.5 font-mono">backend/.env</code> (or your hosting environment), restart the backend and
            reload this page. Restaurant browsing, the cart, previews, confirmations and order tracking all work right now without an AI key.
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Link href="/restaurants" className="btn-primary !px-4 !py-2 text-xs">
              <UtensilsCrossed className="h-3.5 w-3.5" aria-hidden /> Browse restaurants
            </Link>
            <Link href="/cart" className="btn-ghost !px-4 !py-2 text-xs">
              Open cart
            </Link>
            <Link href="/orders" className="btn-ghost !px-4 !py-2 text-xs">
              My orders
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Chat page                                                           */
/* ------------------------------------------------------------------ */
function ChatInner() {
  const { token, refreshCart } = useSession();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [liveTool, setLiveTool] = useState<{ name: string } | null>(null);
  const [convId, setConvId] = useState<string | null>(null);
  const [convs, setConvs] = useState<ConversationSummary[]>([]);
  const [aiStatus, setAiStatus] = useState<AiStatus | null>(null);
  const [configProblem, setConfigProblem] = useState<AiStatus | null>(null);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [loadingConv, setLoadingConv] = useState(false);

  const bottomRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const argsRef = useRef<Record<string, Record<string, unknown>>>({});
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const loadStatus = useCallback(async () => {
    try {
      const status = await api<AiStatus>("/api/chat/status");
      setAiStatus(status);
    } catch {
      /* the chat request itself will report problems */
    }
  }, []);

  const loadConversations = useCallback(async () => {
    if (!token) return;
    try {
      const res = await api<{ ok: true; conversations: ConversationSummary[] }>("/api/chat/conversations", { token });
      setConvs(res.conversations || []);
    } catch {
      /* non-fatal */
    }
  }, [token]);

  const newChat = useCallback(() => {
    if (abortRef.current) abortRef.current.abort();
    setConvId(null);
    setMessages([]);
    setStreamError(null);
    setLiveTool(null);
    try {
      window.localStorage.removeItem(CHAT_CONV_KEY);
    } catch {
      /* ignore */
    }
    textareaRef.current?.focus();
  }, []);

  const openConversation = useCallback(
    async (id: string) => {
      if (!token) return;
      setLoadingConv(true);
      setStreamError(null);
      try {
        const res = await api<{
          ok: true;
          conversation: { id: string; title: string };
          messages: Array<{ id: string | number; role: "user" | "assistant"; content: string; trace?: TraceStep[]; cards?: Card[]; usage?: ChatUsage }>;
        }>(`/api/chat/conversations/${id}`, { token });
        setMessages(
          (res.messages || []).map((m) => ({
            id: `h-${m.id}`,
            role: m.role,
            content: m.content,
            trace: m.trace || [],
            cards: m.cards || [],
            usage: m.usage,
          })),
        );
        setConvId(res.conversation.id);
        try {
          window.localStorage.setItem(CHAT_CONV_KEY, res.conversation.id);
        } catch {
          /* ignore */
        }
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) {
          setConvId(null);
          setMessages([]);
          try {
            window.localStorage.removeItem(CHAT_CONV_KEY);
          } catch {
            /* ignore */
          }
        } else {
          setStreamError(errorText(err));
        }
      } finally {
        setLoadingConv(false);
      }
    },
    [token],
  );

  const deleteConversation = useCallback(
    async (id: string) => {
      if (!token || streaming) return;
      try {
        await api(`/api/chat/conversations/${id}`, { method: "DELETE", token });
        if (convId === id) newChat();
        await loadConversations();
      } catch (err) {
        setStreamError(errorText(err));
      }
    },
    [token, streaming, convId, newChat, loadConversations],
  );

  // Initial load: AI status, conversation list and the last open conversation.
  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    void (async () => {
      await loadStatus();
      await loadConversations();
      let stored: string | null = null;
      try {
        stored = window.localStorage.getItem(CHAT_CONV_KEY);
      } catch {
        stored = null;
      }
      if (!cancelled && stored) await openConversation(stored);
    })();
    return () => {
      cancelled = true;
    };
  }, [token, loadStatus, loadConversations, openConversation]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
  }, [messages, liveTool]);

  const sendMessage = useCallback(
    async (raw: string) => {
      const text = raw.trim();
      if (!token || !text || streaming || configProblem) return;
      setInput("");
      setStreamError(null);
      const stamp = Date.now();
      const userId = `u-${stamp}`;
      const asstId = `a-${stamp}`;
      setMessages((prev) => [
        ...prev,
        { id: userId, role: "user", content: text, trace: [], cards: [] },
        { id: asstId, role: "assistant", content: "", trace: [], cards: [], pending: true },
      ]);
      setStreaming(true);
      setLiveTool(null);
      argsRef.current = {};
      const controller = new AbortController();
      abortRef.current = controller;
      const patch = (fn: (m: ChatMessage) => ChatMessage) => setMessages((prev) => prev.map((m) => (m.id === asstId ? fn(m) : m)));

      try {
        await streamChat(
          token,
          { message: text, conversation_id: convId },
          (ev) => {
            switch (ev.type) {
              case "start": {
                const cid = typeof ev.conversation_id === "string" ? ev.conversation_id : "";
                if (cid) {
                  setConvId(cid);
                  try {
                    window.localStorage.setItem(CHAT_CONV_KEY, cid);
                  } catch {
                    /* ignore */
                  }
                }
                break;
              }
              case "token": {
                const piece = typeof ev.text === "string" ? ev.text : "";
                if (piece) patch((m) => ({ ...m, content: m.content + piece }));
                break;
              }
              case "tool_start": {
                const id = String(ev.id || "");
                const args = (ev.arguments && typeof ev.arguments === "object" ? ev.arguments : {}) as Record<string, unknown>;
                argsRef.current[id] = args;
                setLiveTool({ name: String(ev.name || "tool") });
                break;
              }
              case "tool_end": {
                const step: TraceStep = {
                  name: String(ev.name || ""),
                  arguments: argsRef.current[String(ev.id || "")] || {},
                  ok: Boolean(ev.ok),
                  summary: String(ev.summary || ""),
                  duration_ms: Number(ev.duration_ms || 0),
                };
                const newCards = Array.isArray(ev.cards) ? (ev.cards as Card[]) : [];
                patch((m) => ({ ...m, trace: [...m.trace, step], cards: [...m.cards, ...newCards] }));
                setLiveTool(null);
                break;
              }
              case "error": {
                setStreamError(String(ev.message || "The Genie hit an error."));
                break;
              }
              case "done": {
                const failed = Boolean(ev.error);
                patch((m) => ({
                  ...m,
                  trace: Array.isArray(ev.trace) ? (ev.trace as TraceStep[]) : m.trace,
                  cards: Array.isArray(ev.cards) ? (ev.cards as Card[]) : m.cards,
                  usage: (ev.usage as ChatUsage) || m.usage,
                  error: failed,
                  pending: false,
                }));
                break;
              }
              default:
                break;
            }
          },
          controller.signal,
        );
        void loadConversations();
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          patch((m) => ({ ...m, pending: false, content: m.content || "_Stopped._" }));
        } else {
          if (err instanceof ApiError) {
            if (err.code === "AI_NOT_CONFIGURED") setConfigProblem(err.details as unknown as AiStatus);
            setStreamError(err.message);
          } else {
            setStreamError(errorText(err));
          }
          patch((m) => ({ ...m, pending: false }));
        }
      } finally {
        setStreaming(false);
        setLiveTool(null);
        abortRef.current = null;
      }
    },
    [token, streaming, configProblem, convId, loadConversations],
  );

  function stop() {
    abortRef.current?.abort();
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!streaming && input.trim()) void sendMessage(input);
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      if (!streaming && input.trim() && !configProblem) void sendMessage(input);
    }
  }

  const aiOff = Boolean(configProblem) || (aiStatus !== null && !aiStatus.configured);

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="eyebrow mb-1">Twiggy Genie</p>
          <h1 className="font-display text-3xl font-semibold tracking-tight text-espresso sm:text-4xl">What are you craving?</h1>
        </div>
        {aiStatus ? (
          aiStatus.configured ? (
            <span className="chip bg-emerald-100 text-emerald-900">
              <Sparkles className="h-3 w-3" aria-hidden /> AI ready · {aiStatus.provider} / {aiStatus.model}
            </span>
          ) : (
            <span className="chip bg-amber-100 text-amber-900">
              <CircleAlert className="h-3 w-3" aria-hidden /> AI not configured
            </span>
          )
        ) : null}
      </div>

      <div className="grid gap-5 lg:grid-cols-[250px_1fr]">
        {/* Desktop conversation sidebar */}
        <aside className="card hidden max-h-[calc(100vh-7.5rem)] flex-col p-3 lg:sticky lg:top-24 lg:flex">
          <button type="button" className="btn-primary w-full !justify-center !py-2.5 text-xs" onClick={newChat} disabled={streaming}>
            <Plus className="h-3.5 w-3.5" aria-hidden /> New chat
          </button>
          <p className="mt-4 px-2 text-[10px] font-semibold uppercase tracking-wider text-cocoa/55">Conversations</p>
          <div className="warm-scroll mt-2 flex-1 space-y-1 overflow-y-auto pr-1">
            {convs.length === 0 ? (
              <p className="px-2 py-4 text-xs leading-relaxed text-cocoa/60">No conversations yet. Ask Genie for a dish to get started.</p>
            ) : (
              convs.map((c) => {
                const active = c.id === convId;
                return (
                  <div key={c.id} className={cx("group flex items-center gap-1 rounded-xl pr-1 transition", active ? "bg-espresso text-cream" : "hover:bg-cream-deep")}>
                    <button
                      type="button"
                      onClick={() => void openConversation(c.id)}
                      disabled={streaming || loadingConv || active}
                      className="min-w-0 flex-1 cursor-pointer px-3 py-2 text-left disabled:cursor-default"
                    >
                      <span className="block truncate text-xs font-semibold">{c.title || "Conversation"}</span>
                      <span className={cx("mt-0.5 block truncate text-[11px]", active ? "text-cream/65" : "text-cocoa/65")}>
                        {c.last_message || timeAgo(c.updated_at)}
                      </span>
                    </button>
                    <button
                      type="button"
                      onClick={() => void deleteConversation(c.id)}
                      disabled={streaming}
                      aria-label={`Delete conversation ${c.title}`}
                      className={cx(
                        "flex h-7 w-7 shrink-0 cursor-pointer items-center justify-center rounded-full opacity-0 transition group-hover:opacity-100 focus:opacity-100 disabled:opacity-0",
                        active ? "hover:bg-cream/15" : "hover:bg-red-50 hover:text-red-700",
                      )}
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden />
                    </button>
                  </div>
                );
              })
            )}
          </div>
          <p className="mt-3 border-t border-amber-900/10 px-2 pt-3 text-[11px] leading-relaxed text-cocoa/65">
            Genie plans with the same 8 MCP tools external clients use. Every tool call is shown under each answer.
          </p>
        </aside>

        {/* Chat panel */}
        <section className="card flex h-[calc(100dvh-19rem)] min-h-[480px] flex-col overflow-hidden lg:h-[calc(100vh-11rem)]">
          {/* Mobile conversation bar */}
          <div className="flex items-center gap-2 border-b border-amber-900/10 px-3 py-2 lg:hidden">
            <select
              className="input !py-2 text-xs"
              value={convId || ""}
              onChange={(e) => {
                const v = e.target.value;
                if (v) void openConversation(v);
                else newChat();
              }}
              disabled={streaming || loadingConv}
              aria-label="Conversation"
            >
              <option value="">New conversation</option>
              {convs.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.title || "Conversation"}
                </option>
              ))}
            </select>
            <button type="button" className="btn-ghost shrink-0 !px-3 !py-2 text-xs" onClick={newChat} disabled={streaming}>
              <Plus className="h-3.5 w-3.5" aria-hidden /> New
            </button>
          </div>

          <div className="warm-scroll flex-1 space-y-5 overflow-y-auto px-4 py-4 sm:px-5">
            {aiOff ? <AiSetupPanel status={configProblem || aiStatus} /> : null}

            {loadingConv ? (
              <div className="flex items-center gap-2 py-8 text-sm text-cocoa">
                <Spinner /> Loading conversation…
              </div>
            ) : null}

            {!loadingConv && messages.length === 0 && !aiOff ? (
              <div className="mx-auto max-w-xl py-4 text-center sm:py-8">
                <span className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-espresso text-amber-300 shadow-[0_14px_28px_-14px_rgba(42,28,17,0.9)]">
                  <Sparkles className="h-6 w-6" aria-hidden />
                </span>
                <h2 className="mt-4 font-display text-2xl font-semibold text-espresso">Namaste, I&rsquo;m Genie.</h2>
                <p className="mx-auto mt-2 max-w-md text-sm leading-relaxed text-cocoa">
                  Tell me what you feel like eating. I&rsquo;ll find open restaurants that suit your profile, build your cart, show a full preview and
                  only place the order when you say yes.
                </p>
                <div className="mt-5 flex flex-wrap justify-center gap-2">
                  {SUGGESTIONS.map((s) => (
                    <button
                      key={s}
                      type="button"
                      onClick={() => void sendMessage(s)}
                      disabled={streaming}
                      className="cursor-pointer rounded-full border border-amber-900/15 bg-parchment px-3.5 py-2 text-xs font-medium text-espresso transition hover:border-saffron hover:bg-amber-50 disabled:opacity-50"
                    >
                      {s}
                    </button>
                  ))}
                </div>
              </div>
            ) : null}

            {!loadingConv && messages.length > 0 && !aiOff ? (
              <div className="flex flex-wrap gap-2">
                {SUGGESTIONS.map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => void sendMessage(s)}
                    disabled={streaming}
                    className="cursor-pointer rounded-full border border-amber-900/10 bg-cream/70 px-3 py-1.5 text-[11px] font-medium text-cocoa transition hover:border-saffron hover:bg-amber-50 hover:text-espresso disabled:opacity-50"
                  >
                    {s}
                  </button>
                ))}
              </div>
            ) : null}

            {messages.map((m) =>
              m.role === "user" ? (
                <div key={m.id} className="rise flex justify-end">
                  <div className="max-w-[88%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-espresso px-4 py-2.5 text-sm leading-relaxed text-cream sm:max-w-[80%]">
                    {m.content}
                  </div>
                </div>
              ) : (
                <div key={m.id} className="rise flex gap-2.5">
                  <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-espresso text-amber-300">
                    <Sparkles className="h-4 w-4" aria-hidden />
                  </span>
                  <div className="min-w-0 flex-1 space-y-2">
                    {m.content ? (
                      <div className="rounded-2xl rounded-tl-md border border-amber-900/10 bg-parchment px-4 py-3">
                        <RichText text={m.content} />
                      </div>
                    ) : null}
                    {m.pending && !m.content && !liveTool ? (
                      <div className="inline-flex items-center gap-1.5 rounded-2xl rounded-tl-md border border-amber-900/10 bg-parchment px-4 py-3.5" aria-label="Genie is thinking">
                        <span className="typing-dot h-1.5 w-1.5 rounded-full bg-cocoa/70" />
                        <span className="typing-dot h-1.5 w-1.5 rounded-full bg-cocoa/70" style={{ animationDelay: "0.15s" }} />
                        <span className="typing-dot h-1.5 w-1.5 rounded-full bg-cocoa/70" style={{ animationDelay: "0.3s" }} />
                      </div>
                    ) : null}
                    {m.trace.length > 0 ? <ToolTrace trace={m.trace} live={Boolean(m.pending)} /> : null}
                    {m.cards.map((card, i) => (
                      <ChatCards
                        key={`${m.id}-card-${i}`}
                        card={card}
                        onOrderPlaced={() => {
                          void refreshCart();
                        }}
                      />
                    ))}
                  </div>
                </div>
              ),
            )}

            {streaming && liveTool ? (
              <div className="flex items-center gap-2 pl-10 text-xs text-cocoa">
                <span className="inline-flex items-center gap-2 rounded-full border border-amber-900/10 bg-cream px-3 py-1.5">
                  <Spinner className="h-3.5 w-3.5" /> Calling <code className="font-semibold text-espresso">{liveTool.name}</code> via MCP…
                </span>
              </div>
            ) : null}
            <div ref={bottomRef} />
          </div>

          {streamError ? (
            <div className="px-4 pb-2 sm:px-5">
              <Notice tone="error" title="Something went wrong">
                {streamError}
              </Notice>
            </div>
          ) : null}

          <form onSubmit={onSubmit} className="border-t border-amber-900/10 bg-parchment/80 p-3 sm:p-4">
            <div className="flex items-end gap-2">
              <textarea
                ref={textareaRef}
                className="input max-h-36 min-h-[46px] flex-1 resize-none !py-3"
                rows={1}
                value={input}
                onChange={(e) => setInput(e.target.value.slice(0, 4000))}
                onKeyDown={onKeyDown}
                placeholder={aiOff ? "Genie chat is off until an LLM key is configured" : "Ask Genie for a dish, a restaurant, or tell it to track your order…"}
                disabled={aiOff}
                aria-label="Message Genie"
              />
              {streaming ? (
                <button type="button" onClick={stop} className="btn-primary !h-[46px] !w-[46px] !shrink-0 !p-0" aria-label="Stop generating">
                  <Square className="h-4 w-4" aria-hidden />
                </button>
              ) : (
                <button type="submit" className="btn-accent !h-[46px] !w-[46px] !shrink-0 !p-0" disabled={!input.trim() || aiOff} aria-label="Send message">
                  <Send className="h-4 w-4" aria-hidden />
                </button>
              )}
            </div>
            <p className="mt-2 hidden text-center text-[11px] text-cocoa/60 sm:block">
              Enter to send · Shift+Enter for a new line. Totals, dietary checks and confirmations always come from the server — never from the model alone.
            </p>
          </form>
        </section>
      </div>
    </div>
  );
}

export default function ChatPage() {
  return (
    <SessionGate>
      <ChatInner />
    </SessionGate>
  );
}
