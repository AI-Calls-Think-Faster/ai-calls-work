/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_URL?: string;
  readonly VITE_API_BASE_URL?: string;
  readonly VITE_API_PROXY_TARGET?: string;
  readonly VITE_ENABLE_IVI_MEDIA?: string;
  readonly VITE_IVI_API_BASE_URL?: string;
  readonly VITE_USE_MOCKS?: string;
  readonly VITE_MOCK_LATENCY_MS?: string;
  readonly VITE_MAX_UPLOAD_MB?: string;
  readonly VITE_VOICE_MAX_SECONDS?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
