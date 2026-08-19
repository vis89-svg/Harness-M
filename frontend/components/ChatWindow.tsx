"use client";

import { useEffect, useRef, useState } from "react";
import { chat, files, API_URL } from "@/lib/api";
import type { Message, UploadedFile } from "@/lib/types";

const MODELS = [
  "openai/gpt-oss-20b",
  "openai/gpt-oss-120b",
  "groq/compound-mini",
];

interface ChatWindowProps {
  conversationId: number | null;
  onTitleChanged: () => void;
}

interface EditingState {
  messageId: number;
  content: string;
}

export default function ChatWindow({ conversationId, onTitleChanged }: ChatWindowProps) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [model, setModel] = useState<string>(MODELS[0]);
  const [busy, setBusy] = useState(false);
  const [streamingText, setStreamingText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<EditingState | null>(null);
  const [pendingFile, setPendingFile] = useState<UploadedFile | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState<number | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [prevConversationId, setPrevConversationId] = useState(conversationId);
  const bottomRef = useRef<HTMLDivElement>(null);

  // Reset transient state when switching conversations (render-time adjustment)
  if (prevConversationId !== conversationId) {
    setPrevConversationId(conversationId);
    setMessages([]);
    setStreamingText(null);
    setError(null);
    setEditing(null);
    setPendingFile(null);
    setUploadError(null);
  }

  useEffect(() => {
    if (!conversationId) return;
    let cancelled = false;
    chat
      .messages(conversationId)
      .then((msgs) => {
        if (!cancelled) setMessages(msgs);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load messages");
      });
    return () => {
      cancelled = true;
    };
  }, [conversationId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streamingText]);

  if (!conversationId) {
    return (
      <main className="flex flex-1 items-center justify-center bg-white text-gray-400">
        Select a conversation or start a new chat.
      </main>
    );
  }

  const convId: number = conversationId;

  async function handleDownload(fileId: number, fallbackName: string) {
    if (downloading !== null) return;
    setDownloading(fileId);
    try {
      const { blob, filename } = await files.download(fileId);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename || fallbackName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Download failed");
    } finally {
      setDownloading(null);
    }
  }

  async function handleDownloadFromUrl(path: string) {
    const match = path.match(/\/files\/(\d+)\/download\/?$/);
    if (!match) return;
    await handleDownload(Number(match[1]), "spreadsheet.xlsx");
  }

  async function handleSend(e?: React.FormEvent) {
    e?.preventDefault();
    const content = input.trim();
    if (!content || busy) return;

    const fileId = pendingFile?.id;
    setInput("");
    setPendingFile(null);
    setUploadError(null);
    setError(null);
    setBusy(true);

    const tempUser: Message = {
      id: Date.now(),
      conversation: convId,
      role: "user",
      content,
      model: model,
      token_count: 0,
      created_at: new Date().toISOString(),
      attached_name: pendingFile?.name,
    };
    setMessages((prev) => [...prev, tempUser]);
    setStreamingText("");

    try {
      const saved = await chat.stream(convId, content, model, (delta) => {
        setStreamingText((prev) => (prev ?? "") + delta);
      }, fileId);
      setMessages((prev) => [...prev, saved]);
      onTitleChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Request failed");
      setStreamingText(null);
    } finally {
      setBusy(false);
      setStreamingText(null);
    }
  }

  async function handleFileSelect(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || busy) return;
    setUploadError(null);
    try {
      const uploaded = await files.upload(file);
      setPendingFile(uploaded);
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Upload failed");
    }
  }

  async function handleRegenerate(messageId: number) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const result = await chat.regenerate(convId, model);
      setMessages((prev) =>
        prev.map((m) => (m.id === messageId ? result.message : m)),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Regeneration failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleEditSave() {
    if (!editing || busy) return;
    const newContent = editing.content.trim();
    if (!newContent) return;

    setBusy(true);
    setError(null);
    try {
      await chat.edit(convId, editing.messageId, newContent);
      // Backend truncates messages after the edited point; reload the full list
      const msgs = await chat.messages(convId);
      setMessages(msgs);
      setEditing(null);
      onTitleChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Edit failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="flex flex-1 flex-col bg-white">
      <header className="flex items-center justify-between border-b border-gray-200 px-4 py-2">
        <label className="text-sm text-gray-500">
          Model
          <select
            value={model}
            onChange={(e) => setModel(e.target.value)}
            className="ml-2 rounded-lg border border-gray-300 px-2 py-1 text-sm"
          >
            {MODELS.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </label>
      </header>

      <div className="flex-1 space-y-4 overflow-y-auto px-4 py-6">
        {messages.length === 0 && !streamingText && (
          <p className="pt-16 text-center text-gray-400">
            Ask the assistant anything.
          </p>
        )}

        {messages.map((m) => (
          <MessageBubble
            key={m.id}
            message={m}
            editing={editing?.messageId === m.id}
            editingContent={editing?.content ?? m.content}
            onEditingContentChange={(content) =>
              setEditing({ messageId: m.id, content })
            }
            onEdit={() => setEditing({ messageId: m.id, content: m.content })}
            onEditCancel={() => setEditing(null)}
            onEditSave={handleEditSave}
            onRegenerate={() => handleRegenerate(m.id)}
            onDownload={handleDownloadFromUrl}
            busy={busy}
          />
        ))}

        {streamingText !== null && (
          <div className="flex gap-3">
            <div className="flex-1 rounded-2xl rounded-tl-sm bg-gray-100 px-4 py-3 text-sm whitespace-pre-wrap">
              {streamingText}
              <span className="animate-pulse">▍</span>
            </div>
          </div>
        )}

        {error && (
          <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>
        )}

        <div ref={bottomRef} />
      </div>

      <form onSubmit={handleSend} className="border-t border-gray-200 p-4">
        {pendingFile && (
          <div className="mb-2 flex items-center gap-2 rounded-lg bg-indigo-50 px-3 py-1.5 text-xs text-indigo-700">
            <span className="truncate">Attached: {pendingFile.name}</span>
            <button
              type="button"
              onClick={() => handleDownload(pendingFile.id, pendingFile.name)}
              className="shrink-0 underline hover:text-indigo-900"
              title="Download file"
            >
              {downloading === pendingFile.id ? "downloading…" : "download"}
            </button>
            <button
              type="button"
              onClick={() => setPendingFile(null)}
              className="shrink-0 rounded px-1 hover:bg-indigo-100"
              title="Remove attachment"
            >
              x
            </button>
          </div>
        )}
        {uploadError && (
          <p className="mb-2 rounded-lg bg-red-50 px-3 py-1.5 text-xs text-red-700">
            {uploadError}
          </p>
        )}
        <div className="flex gap-2">
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.txt,.md,.csv,.json,.xlsx,.docx,.doc"
            className="hidden"
            onChange={handleFileSelect}
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            disabled={busy}
            title="Attach a file"
            className="rounded-lg border border-gray-300 px-3 text-gray-500 hover:border-indigo-400 hover:text-indigo-600 disabled:opacity-50"
          >
            +
          </button>
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSend();
              }
            }}
            rows={2}
            placeholder="Type a message..."
            className="flex-1 resize-none rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
          />
          <button
            type="submit"
            disabled={busy || !input.trim()}
            className="rounded-lg bg-indigo-600 px-5 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {busy ? "..." : "Send"}
          </button>
        </div>
      </form>
    </main>
  );
}

interface MessageBubbleProps {
  message: Message;
  editing: boolean;
  editingContent: string;
  onEditingContentChange: (content: string) => void;
  onEdit: () => void;
  onEditCancel: () => void;
  onEditSave: () => void;
  onRegenerate: () => void;
  onDownload: (path: string) => void;
  busy: boolean;
}

function MessageBubble({
  message,
  editing,
  editingContent,
  onEditingContentChange,
  onEdit,
  onEditCancel,
  onEditSave,
  onRegenerate,
  onDownload,
  busy,
}: MessageBubbleProps) {
  const isUser = message.role === "user";
  const [copied, setCopied] = useState(false);

  function toTsv(): string {
    const lines: string[] = [];
    if (message.table_headers?.length) {
      lines.push(message.table_headers.join("\t"));
    }
    (message.table_rows ?? []).forEach((row) =>
      lines.push(row.map((cell) => String(cell)).join("\t")),
    );
    return lines.join("\n");
  }

  async function handleCopyTable() {
    try {
      await navigator.clipboard.writeText(toTsv());
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // clipboard unavailable - ignore
    }
  }

  const downloadHref = message.download_url
    ? `${API_URL}${message.download_url}`
    : null;

  return (
    <div className={`flex gap-3 ${isUser ? "justify-end" : "justify-start"}`}>
      <div className={`max-w-[80%] ${isUser ? "order-1" : ""}`}>
        <div
          className={`rounded-2xl px-4 py-3 text-sm whitespace-pre-wrap ${
            isUser
              ? "rounded-tr-sm bg-indigo-600 text-white"
              : "rounded-tl-sm bg-gray-100 text-gray-800"
          }`}
        >
          {editing ? (
            <textarea
              value={editingContent}
              onChange={(e) => onEditingContentChange(e.target.value)}
              rows={3}
              autoFocus
              className="w-full resize-none rounded-lg border border-gray-300 px-2 py-1 text-sm text-gray-900 focus:outline-none"
            />
          ) : (
            <>
              {message.content}
              {isUser && message.attached_name && (
                <div
                  className="mt-1.5 flex items-center gap-1 text-xs opacity-80"
                  title="Attached file"
                >
                  <svg
                    className="h-3.5 w-3.5 shrink-0"
                    viewBox="0 0 20 20"
                    fill="currentColor"
                  >
                    <path d="M9 2a2 2 0 0 0-2 2v9.5a3.5 3.5 0 0 0 7 0V5h-1v8.5a2.5 2.5 0 0 1-5 0V4a1 1 0 0 1 2 0v9a.5.5 0 0 0 1 0V4a2 2 0 0 0-2-2z" />
                  </svg>
                  <span className="truncate">{message.attached_name}</span>
                </div>
              )}
            </>
          )}

          {!isUser && message.table_headers && (
            <div className="mt-2 overflow-hidden rounded-lg border border-gray-200 bg-white">
              <div className="max-h-64 overflow-auto">
                <table className="w-full text-xs">
                  <thead>
                    <tr className="bg-gray-50 text-left">
                      {message.table_headers.map((h, i) => (
                        <th
                          key={i}
                          className="px-3 py-2 font-semibold text-gray-600"
                        >
                          {String(h)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {(message.table_rows ?? []).map((row, ri) => (
                      <tr key={ri} className={ri % 2 ? "bg-gray-50" : "bg-white"}>
                        {row.map((cell, ci) => (
                          <td key={ci} className="px-3 py-1.5 text-gray-700">
                            {String(cell)}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="flex items-center justify-end gap-2 border-t border-gray-100 px-3 py-1.5">
                <button
                  onClick={handleCopyTable}
                  title="Copy table (TSV, pasteable into Excel)"
                  className="flex items-center gap-1 rounded px-2 py-1 text-xs text-gray-500 hover:bg-gray-100 hover:text-indigo-600"
                >
                  {copied ? (
                    <span className="text-green-600">Copied!</span>
                  ) : (
                    <>
                      <svg
                        className="h-3.5 w-3.5"
                        viewBox="0 0 20 20"
                        fill="currentColor"
                      >
                        <path d="M8 2a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V6.414A2 2 0 0 0 17.414 5L14 1.586A2 2 0 0 0 12.586 1H8zm6 5h2.586L13 4.414V7h1z" />
                      </svg>
                      Copy
                    </>
                  )}
                </button>
                {downloadHref && (
                  <button
                    onClick={() => onDownload(downloadHref)}
                    title="Download spreadsheet"
                    className="flex items-center gap-1 rounded px-2 py-1 text-xs text-gray-500 hover:bg-gray-100 hover:text-indigo-600"
                  >
                    <svg
                      className="h-3.5 w-3.5"
                      viewBox="0 0 20 20"
                      fill="currentColor"
                    >
                      <path d="M10 3a1 1 0 0 1 1 1v7.586l2.293-2.293a1 1 0 1 1 1.414 1.414l-4 4a1 1 0 0 1-1.414 0l-4-4a1 1 0 1 1 1.414-1.414L9 11.586V4a1 1 0 0 1 1-1z" />
                      <path d="M3 15a1 1 0 0 1 1 1v1h12v-1a1 1 0 1 1 2 0v1a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-1a1 1 0 0 1 1-1z" />
                    </svg>
                    Download
                  </button>
                )}
              </div>
            </div>
          )}
        </div>

        <div className="mt-1 flex gap-2 text-xs text-gray-400">
          {editing ? (
            <>
              <button onClick={onEditSave} disabled={busy} className="hover:text-indigo-600">
                Save
              </button>
              <button onClick={onEditCancel} className="hover:text-gray-600">
                Cancel
              </button>
            </>
          ) : (
            <>
              {isUser && (
                <button onClick={onEdit} disabled={busy} className="hover:text-indigo-600">
                  Edit
                </button>
              )}
              {!isUser && (
                <button
                  onClick={onRegenerate}
                  disabled={busy}
                  className="hover:text-indigo-600"
                >
                  Regenerate
                </button>
              )}
              {message.model && (
                <span className="ml-auto">{message.model.split("/").pop()}</span>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}