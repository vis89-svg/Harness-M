"use client";

import { useState } from "react";
import type { Conversation } from "@/lib/types";

interface ChatSidebarProps {
  conversations: Conversation[];
  activeId: number | null;
  onSelect: (id: number) => void;
  onNewChat: () => void;
  onDelete: (id: number) => void;
  onLogout: () => void;
}

export default function ChatSidebar({
  conversations,
  activeId,
  onSelect,
  onNewChat,
  onDelete,
  onLogout,
}: ChatSidebarProps) {
  const [confirmDelete, setConfirmDelete] = useState<number | null>(null);

  return (
    <aside className="flex w-64 shrink-0 flex-col border-r border-gray-200 bg-gray-50">
      <div className="p-3">
        <button
          onClick={onNewChat}
          className="w-full rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
        >
          + New chat
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto px-2 pb-2">
        {conversations.length === 0 && (
          <p className="px-3 py-4 text-sm text-gray-400">
            No conversations yet.
          </p>
        )}
        {conversations.map((c) => (
          <div
            key={c.id}
            className={`group mb-1 flex items-center rounded-lg px-3 py-2 text-sm cursor-pointer ${
              c.id === activeId
                ? "bg-indigo-100 text-indigo-900"
                : "text-gray-700 hover:bg-gray-200"
            }`}
            onClick={() => onSelect(c.id)}
          >
            <span className="flex-1 truncate">{c.title}</span>
            {confirmDelete === c.id ? (
              <span className="flex gap-1">
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    onDelete(c.id);
                    setConfirmDelete(null);
                  }}
                  className="rounded bg-red-600 px-1.5 py-0.5 text-xs text-white"
                >
                  Sure
                </button>
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    setConfirmDelete(null);
                  }}
                  className="rounded bg-gray-300 px-1.5 py-0.5 text-xs text-gray-700"
                >
                  No
                </button>
              </span>
            ) : (
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  setConfirmDelete(c.id);
                }}
                className="hidden text-xs text-gray-400 hover:text-red-600 group-hover:block"
                aria-label="Delete conversation"
              >
                ✕
              </button>
            )}
          </div>
        ))}
      </nav>

      <div className="border-t border-gray-200 p-3">
        <button
          onClick={onLogout}
          className="w-full rounded-lg border border-gray-300 px-4 py-2 text-sm text-gray-700 hover:bg-gray-200"
        >
          Sign out
        </button>
      </div>
    </aside>
  );
}