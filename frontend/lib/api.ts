import type { Conversation, Message, UploadedFile, User } from "./types";

export const API_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const TOKEN_KEY = "chat_token";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null) {
  if (typeof window === "undefined") return;
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  const token = getToken();
  if (token) headers.Authorization = `Token ${token}`;

  const res = await fetch(`${API_URL}${path}`, { ...options, headers });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      detail = body.detail ?? body.error ?? JSON.stringify(body);
    } catch {
      // ignore parse errors
    }
    throw new ApiError(res.status, detail);
  }

  return res.json() as Promise<T>;
}

export interface AuthResponse {
  token: string;
  user: User;
}

export const auth = {
  register: (username: string, email: string, password: string) =>
    apiFetch<AuthResponse>("/api/auth/register/", {
      method: "POST",
      body: JSON.stringify({ username, email, password }),
    }),
  login: (username: string, password: string) =>
    apiFetch<AuthResponse>("/api/auth/login/", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  logout: () => apiFetch<{ success: boolean }>("/api/auth/logout/", { method: "POST" }),
  me: () => apiFetch<{ user: User }>("/api/auth/me/"),
};

export const conversations = {
  list: () => apiFetch<Conversation[]>("/api/conversations/conversations/"),
  create: (title = "New Chat") =>
    apiFetch<Conversation>("/api/conversations/conversations/", {
      method: "POST",
      body: JSON.stringify({ title }),
    }),
  delete: (id: number) =>
    apiFetch<{ success: boolean }>(`/api/conversations/conversations/${id}/`, {
      method: "DELETE",
    }),
};

export const files = {
  upload: async (file: File): Promise<UploadedFile> => {
    const form = new FormData();
    form.append("file", file);
    const headers: Record<string, string> = {};
    const token = getToken();
    if (token) headers.Authorization = `Token ${token}`;
    const res = await fetch(`${API_URL}/api/files/`, {
      method: "POST",
      headers,
      body: form,
    });
    if (!res.ok) {
      let detail = `Upload failed (${res.status})`;
      try {
        const body = await res.json();
        detail = body.detail ?? body.error ?? detail;
      } catch {
        // ignore
      }
      throw new ApiError(res.status, detail);
    }
    return res.json() as Promise<UploadedFile>;
  },
  list: () => apiFetch<{ files: UploadedFile[] }>("/api/files/list/"),
  remove: (id: number) =>
    apiFetch<{ deleted: boolean }>(`/api/files/${id}/`, { method: "DELETE" }),
  downloadUrl: (id: number) => `${API_URL}/api/files/${id}/download/`,
  download: async (id: number): Promise<{ blob: Blob; filename: string }> => {
    const headers: Record<string, string> = {};
    const token = getToken();
    if (token) headers.Authorization = `Token ${token}`;
    const res = await fetch(`${API_URL}/api/files/${id}/download/`, {
      headers,
    });
    if (!res.ok) {
      let detail = `Download failed (${res.status})`;
      try {
        const body = await res.json();
        detail = body.detail ?? body.error ?? detail;
      } catch {
        // ignore
      }
      throw new ApiError(res.status, detail);
    }
    let filename = `download-${id}.xlsx`;
    const disposition = res.headers.get("Content-Disposition") ?? "";
    const match = disposition.match(/filename="?([^"]+)"?/);
    if (match) filename = match[1];
    return { blob: await res.blob(), filename };
  },
};

export const chat = {
  messages: (conversationId: number) =>
    apiFetch<Message[]>(`/api/chat/chat/${conversationId}/messages/`),
  send: (conversationId: number, content: string, model?: string, fileId?: number) =>
    apiFetch<Message>(`/api/chat/chat/${conversationId}/send/`, {
      method: "POST",
      body: JSON.stringify({ content, model, file_id: fileId }),
    }),
  regenerate: (
    conversationId: number,
    model?: string,
    temperature?: number,
  ) =>
    apiFetch<{ message: Message; regenerated: boolean }>(
      `/api/chat/chat/${conversationId}/regenerate/`,
      {
        method: "POST",
        body: JSON.stringify({ model, temperature }),
      },
    ),
  edit: (conversationId: number, messageId: number, newContent: string) =>
    apiFetch<{ message: Message; edited: boolean }>(
      `/api/chat/chat/${conversationId}/edit/`,
      {
        method: "POST",
        body: JSON.stringify({ message_id: messageId, new_content: newContent }),
      },
    ),
  stream: (
    conversationId: number,
    content: string,
    model: string | undefined,
    onDelta: (delta: string) => void,
    fileId?: number,
  ): Promise<Message> =>
    new Promise((resolve, reject) => {
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      const token = getToken();
      if (token) headers.Authorization = `Token ${token}`;

      fetch(`${API_URL}/api/chat/chat/${conversationId}/stream/`, {
        method: "POST",
        headers,
        body: JSON.stringify({ content, model, file_id: fileId }),
      })
        .then(async (res) => {
          if (!res.ok || !res.body) {
            let detail = `Request failed (${res.status})`;
            try {
              const body = await res.json();
              detail = body.detail ?? body.error ?? detail;
            } catch {
              // ignore
            }
            throw new ApiError(res.status, detail);
          }

          const reader = res.body.getReader();
          const decoder = new TextDecoder();
          let buffer = "";

          const process = async (): Promise<Message> => {
            while (true) {
              const { done, value } = await reader.read();
              if (done) break;
              buffer += decoder.decode(value, { stream: true });

              let idx;
              while ((idx = buffer.indexOf("\n\n")) !== -1) {
                const event = buffer.slice(0, idx);
                buffer = buffer.slice(idx + 2);
                if (!event.startsWith("data:")) continue;
                const payload = event.slice(5).trim();
                if (!payload) continue;
                let parsed: Record<string, unknown>;
                try {
                  parsed = JSON.parse(payload);
                } catch {
                  continue;
                }
                if (typeof parsed.delta === "string") {
                  onDelta(parsed.delta);
                } else if (parsed.error) {
                  throw new ApiError(500, String(parsed.error));
                } else if (parsed.done) {
                  return parsed.message as Message;
                }
              }
            }
            throw new ApiError(500, "Stream ended without completion event");
          };

          process().then(resolve, reject);
        })
        .catch(reject);
    }),
};