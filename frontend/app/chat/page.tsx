"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { conversations as conversationsApi } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Conversation } from "@/lib/types";
import ChatSidebar from "@/components/ChatSidebar";
import ChatWindow from "@/components/ChatWindow";

export default function ChatPage() {
  const { user, loading, logout } = useAuth();
  const router = useRouter();
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadConversations = useCallback(async () => {
    try {
      setConversations(await conversationsApi.list());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load conversations");
    }
  }, []);

  useEffect(() => {
    if (loading) return;
    if (!user) {
      router.replace("/login");
      return;
    }
    let cancelled = false;
    conversationsApi
      .list()
      .then((cs) => {
        if (!cancelled) setConversations(cs);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load conversations");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [loading, user, router]);

  async function handleNewChat() {
    setError(null);
    try {
      const convo = await conversationsApi.create();
      setConversations((prev) => [convo, ...prev]);
      setActiveId(convo.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create conversation");
    }
  }

  async function handleDelete(id: number) {
    setError(null);
    try {
      await conversationsApi.delete(id);
      setConversations((prev) => prev.filter((c) => c.id !== id));
      if (activeId === id) setActiveId(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete conversation");
    }
  }

  async function handleLogout() {
    await logout();
    router.replace("/login");
  }

  if (loading || !user) {
    return <div className="flex flex-1 items-center justify-center text-gray-400">Loading...</div>;
  }

  return (
    <div className="flex h-screen overflow-hidden">
      <ChatSidebar
        conversations={conversations}
        activeId={activeId}
        onSelect={setActiveId}
        onNewChat={handleNewChat}
        onDelete={handleDelete}
        onLogout={handleLogout}
      />
      <ChatWindow
        conversationId={activeId}
        onTitleChanged={loadConversations}
      />
      {error && (
        <div className="fixed bottom-4 left-1/2 z-10 -translate-x-1/2 rounded-lg bg-red-50 px-4 py-2 text-sm text-red-700 shadow">
          {error}
        </div>
      )}
    </div>
  );
}