export interface User {
  id: number;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
}

export interface Conversation {
  id: number;
  title: string;
  model: string;
  created_at: string;
  updated_at: string;
}

export interface Message {
  id: number;
  conversation: number;
  role: "user" | "assistant" | "system";
  content: string;
  model: string;
  token_count: number;
  created_at: string;
  table_headers?: (string | number)[] | null;
  table_rows?: (string | number)[][] | null;
  download_url?: string | null;
  attached_name?: string | null;
}

export interface UploadedFile {
  id: number;
  name: string;
  size: number;
  ext: string;
  uploaded_at: string;
  download_url: string;
}