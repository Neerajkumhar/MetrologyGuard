export function getApiBase(): string {
  if (process.env.NEXT_PUBLIC_API_URL) return process.env.NEXT_PUBLIC_API_URL;
  if (typeof window !== "undefined") {
    return `${window.location.protocol}//${window.location.hostname}:8000`;
  }
  return "http://127.0.0.1:8000";
}

export interface UserPublic {
  id: number;
  name: string;
  email: string;
  role: "inspector" | "admin";
  badge_id: string;
  is_active: boolean;
}

export interface InspectionImageItem {
  id: number;
  panel_type: string;
  file_url: string;
  annotated_url: string | null;
  detected_languages: string[];
  pdp_pixel_height: number;
  image_width: number;
  image_height: number;
  blur_score: number;
  contrast_score: number;
  ocr_boxes: { text: string; bbox: [number, number, number, number]; confidence: number; script: string }[];
}

export interface DeclarationResultItem {
  id: number;
  rule_code: string;
  rule_name: string;
  status: "pass" | "warning" | "fail";
  severity: "pass" | "warning" | "critical";
  extracted_value: string | null;
  verified_value: string | null;
  source_panel: string | null;
  source_image_id: number | null;
  bbox: [number, number, number, number] | null;
  estimated_font_mm: number | null;
  relative_font_pct: number | null;
  message: string;
  is_manually_overridden: boolean;
}

export interface InspectionDetail {
  id: number;
  reference_code: string;
  inspector_id: number;
  inspector_name: string;
  source_type: "image" | "url" | "hybrid";
  source_url: string | null;
  fetch_status: string | null;
  product_name: string;
  brand: string | null;
  category: string;
  package_width_cm: number | null;
  package_height_cm: number | null;
  compliance_score: number;
  status: "compliant" | "needs_review" | "non_compliant";
  inspector_notes: string | null;
  created_at: string;
  updated_at: string;
  images: InspectionImageItem[];
  results: DeclarationResultItem[];
}

export interface InspectionListItem {
  id: number;
  reference_code: string;
  inspector_id: number;
  inspector_name: string;
  source_type: string;
  product_name: string;
  brand: string | null;
  category: string;
  compliance_score: number;
  status: "compliant" | "needs_review" | "non_compliant";
  created_at: string;
}

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("complilens_token");
}

export function mediaUrl(path: string | null | undefined): string {
  if (!path) return "";
  if (path.startsWith("http")) return path;
  return `${getApiBase()}${path}`;
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers = new Headers(init.headers || {});
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(init.body instanceof FormData) && !headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }
  const resp = await fetch(`${getApiBase()}${path}`, { ...init, headers });
  if (!resp.ok) {
    let msg = `Request failed (${resp.status})`;
    try {
      const err = await resp.json();
      if (err?.detail) msg = String(err.detail);
    } catch {
      // ignore parse errors
    }
    throw new Error(msg);
  }
  return resp.json() as Promise<T>;
}

export async function downloadFile(path: string, filename: string): Promise<void> {
  const token = getToken();
  const resp = await fetch(`${getApiBase()}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!resp.ok) throw new Error(`Download failed (${resp.status})`);
  const blob = await resp.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
