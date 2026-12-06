import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type FormEvent,
  type RefObject,
} from 'react';
import { MAX_QUERY_LENGTH } from '../api/search';
import type { Modality, SearchInput } from '../api/types';
import { env } from '../config/env';
import {
  MEDIA_MODALITIES,
  MODALITIES,
  detectModalityFromFile,
  detectVideoLink,
} from '../config/modalities';
import { useVoiceRecorder, voiceSupported, type VoiceRecording } from '../hooks/useVoiceRecorder';
import { formatFileSize } from '../utils/format';
import {
  AudioIcon,
  CloseIcon,
  DropIcon,
  ImageIcon,
  PaperclipIcon,
  SearchIcon,
  VideoIcon,
} from './Icons';
import { VoiceNote, VoiceRecorderBar } from './Voice';
import './SearchPanel.css';

// Одна скрепка на все виды медиа: тип определяется по файлу.
const ACCEPT_ALL = MEDIA_MODALITIES.map((m) => MODALITIES[m].accept).join(',');
const MODALITY_ICON = { image: ImageIcon, audio: AudioIcon, video: VideoIcon } as const;

function fileExtLabel(name: string): string {
  const m = /\.([^.]+)$/.exec(name);
  return m ? m[1].toUpperCase() : '';
}

interface SearchPanelProps {
  inputRef: RefObject<HTMLInputElement>;
  greeting: string;
  query: string;
  file: File | null;
  linkUrl: string | null;
  isLoading: boolean;
  validationError: string | null;
  onQueryChange: (value: string) => void;
  onFileChange: (file: File | null) => void;
  onLinkChange: (url: string | null) => void;
  onSubmit: (input: SearchInput) => void;
}

export function SearchPanel({
  inputRef,
  greeting,
  query,
  file,
  linkUrl,
  isLoading,
  validationError,
  onQueryChange,
  onFileChange,
  onLinkChange,
  onSubmit,
}: SearchPanelProps) {
  const [localError, setLocalError] = useState<string | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const [voiceNote, setVoiceNote] = useState<VoiceRecording | null>(null);
  const micAvailable = voiceSupported();
  const recorder = useVoiceRecorder({
    onDone: (recording) => {
      setVoiceNote(recording);
      onLinkChange(null);
      onFileChange(recording.file);
    },
    onError: setLocalError,
  });

  const inlineLinkMatch = !file ? detectVideoLink(query, true) : null;

  const detectedModality: Modality = file
    ? detectModalityFromFile(file) ?? 'image'
    : inlineLinkMatch || linkUrl
      ? 'link'
      : 'text';

  useEffect(() => {
    if (!file || detectedModality !== 'image') {
      setPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(file);
    setPreviewUrl(url);
    return () => {
      URL.revokeObjectURL(url);
    };
  }, [file, detectedModality]);

  const acceptAndSetFile = (candidate: File | null) => {
    setLocalError(null);
    if (!candidate) {
      onFileChange(null);
      return;
    }
    const modality = detectModalityFromFile(candidate);
    if (!modality) {
      setLocalError(
        'Неподдерживаемый формат файла. Прикрепите фото (JPG/PNG/WEBP), аудио (MP3/WAV/OGG) или видео (MP4/WEBM/MOV).',
      );
      return;
    }
    const maxBytes = env.maxUploadMb * 1024 * 1024;
    if (candidate.size > maxBytes) {
      setLocalError(
        `Файл слишком большой (${formatFileSize(candidate.size)}). Максимум — ${env.maxUploadMb} МБ.`,
      );
      return;
    }
    onLinkChange(null);
    onFileChange(candidate);
  };

  const handleFileInput = (e: ChangeEvent<HTMLInputElement>) => {
    const selected = e.target.files?.[0] ?? null;
    acceptAndSetFile(selected);
    e.target.value = '';
  };

  // Файл тащат над окном: строка поиска подсвечивается, а бросок мимо неё не открывает файл
  // во вкладке браузера вместо сайта.
  const [fileOverWindow, setFileOverWindow] = useState(false);
  useEffect(() => {
    let depth = 0;
    const hasFiles = (e: globalThis.DragEvent) => Boolean(e.dataTransfer?.types.includes('Files'));
    const onEnter = (e: globalThis.DragEvent) => {
      if (!hasFiles(e)) return;
      depth += 1;
      setFileOverWindow(true);
    };
    const onLeave = (e: globalThis.DragEvent) => {
      if (!hasFiles(e)) return;
      depth = Math.max(0, depth - 1);
      if (depth === 0) setFileOverWindow(false);
    };
    const onOver = (e: globalThis.DragEvent) => {
      if (hasFiles(e)) e.preventDefault();
    };
    const onEnd = (e: globalThis.DragEvent) => {
      if (hasFiles(e)) e.preventDefault();
      depth = 0;
      setFileOverWindow(false);
      setIsDragging(false);
    };
    window.addEventListener('dragenter', onEnter);
    window.addEventListener('dragleave', onLeave);
    window.addEventListener('dragover', onOver);
    window.addEventListener('drop', onEnd);
    window.addEventListener('dragend', onEnd);
    return () => {
      window.removeEventListener('dragenter', onEnter);
      window.removeEventListener('dragleave', onLeave);
      window.removeEventListener('dragover', onOver);
      window.removeEventListener('drop', onEnd);
      window.removeEventListener('dragend', onEnd);
    };
  }, []);

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    if (recorder.recording) return;
    const dropped = e.dataTransfer.files?.[0] ?? null;
    if (dropped) {
      acceptAndSetFile(dropped);
    }
  };

  const canSubmit = Boolean(query.trim() || file || linkUrl);

  const handleFormSubmit = (e: FormEvent) => {
    e.preventDefault();
    setLocalError(null);
    const trimmedQuery = query.trim();
    if (!canSubmit) {
      setLocalError('Введите запрос, вставьте ссылку на ролик или прикрепите файл.');
      return;
    }
    if (trimmedQuery.length > MAX_QUERY_LENGTH) {
      setLocalError(
        `Запрос слишком длинный (${trimmedQuery.length} симв.). Максимум — ${MAX_QUERY_LENGTH} символов.`,
      );
      return;
    }

    if (detectedModality === 'link') {
      const resolvedUrl = linkUrl || inlineLinkMatch?.url || null;
      const cleanedNote = inlineLinkMatch && !linkUrl
        ? trimmedQuery.replace(inlineLinkMatch.rawUrl, '').trim()
        : trimmedQuery;

      onSubmit({
        modality: 'link',
        query: cleanedNote,
        file: null,
        linkUrl: resolvedUrl,
      });
      return;
    }

    onSubmit({
      modality: detectedModality,
      query: trimmedQuery,
      file,
      linkUrl: null,
    });
  };

  const errorText = localError || validationError;

  return (
    <section className="ivi-container search-section" aria-label="Поиск фильмов и сериалов">
      <div className="search-title-row">
        <h1 className="search-h1">{greeting}</h1>
      </div>

      <div className="search-form-wrap">
        <form onSubmit={handleFormSubmit} noValidate>
          <div
            className={[
              'search-input-shell',
              fileOverWindow && !recorder.recording ? 'search-input-shell--armed' : '',
              isDragging ? 'search-input-shell--drag' : '',
            ]
              .filter(Boolean)
              .join(' ')}
            onDragOver={(e) => {
              if (recorder.recording || !e.dataTransfer.types.includes('Files')) return;
              e.preventDefault();
              e.dataTransfer.dropEffect = 'copy';
              setIsDragging(true);
            }}
            onDragLeave={(e) => {
              // Переход на дочерний элемент строки — не уход с неё.
              if (e.relatedTarget instanceof Node && e.currentTarget.contains(e.relatedTarget)) return;
              setIsDragging(false);
            }}
            onDrop={handleDrop}
          >
            {isDragging && (
              <div className="search-dropzone" aria-hidden="true">
                <DropIcon />
                <span>Отпустите, чтобы прикрепить</span>
              </div>
            )}
            {recorder.recording ? (
              <VoiceRecorderBar
                elapsedMs={recorder.elapsedMs}
                levels={recorder.levels}
                onCancel={() => recorder.stop(true)}
                onDone={() => recorder.stop(false)}
              />
            ) : (
              <>
                <input
                  ref={inputRef}
                  type="text"
                  className="search-input-field"
                  value={query}
                  maxLength={MAX_QUERY_LENGTH + 200}
                  onChange={(e) => {
                    setLocalError(null);
                    if (linkUrl) {
                      onLinkChange(null);
                    }
                    onQueryChange(e.target.value);
                  }}
                  placeholder="Фильм, настроение, описание сцены или ссылка на ролик…"
                  aria-label="Поисковый запрос"
                />

                <div className="search-input-actions">
                  <button
                    type="button"
                    className={`search-media-btn ${
                      file && file !== voiceNote?.file ? 'search-media-btn--active' : ''
                    }`}
                    title={`Прикрепить фото, аудио или видео до ${env.maxUploadMb} МБ`}
                    aria-label="Прикрепить файл"
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <PaperclipIcon />
                  </button>

                  {micAvailable && (
                    <button
                      type="button"
                      className={`search-media-btn ${
                        voiceNote && file === voiceNote.file ? 'search-media-btn--active' : ''
                      }`}
                      title={`Записать голос или звук фильма, до ${env.voiceMaxSeconds} с`}
                      aria-label="Записать голос"
                      onClick={() => {
                        setLocalError(null);
                        void recorder.start();
                      }}
                    >
                      <AudioIcon />
                    </button>
                  )}

                  <button
                    type="submit"
                    className={`search-submit-btn ${canSubmit ? 'search-submit-btn--ready' : ''}`}
                    disabled={isLoading}
                    aria-label="Найти"
                    title="Найти"
                  >
                    <SearchIcon />
                  </button>
                </div>
              </>
            )}
          </div>

          <input
            ref={fileInputRef}
            type="file"
            className="visually-hidden"
            accept={ACCEPT_ALL}
            onChange={handleFileInput}
          />
        </form>

        {file && (
          <div className="search-attachment-row">
            {voiceNote && voiceNote.file === file ? (
              <VoiceNote
                file={voiceNote.file}
                durationMs={voiceNote.durationMs}
                peaks={voiceNote.peaks}
                onRemove={() => onFileChange(null)}
              />
            ) : (
              <FileChip
                file={file}
                modality={detectedModality}
                previewUrl={previewUrl}
                onRemove={() => onFileChange(null)}
              />
            )}
          </div>
        )}

        {errorText && (
          <p className="search-helper-error" role="alert">
            {errorText}
          </p>
        )}
      </div>
    </section>
  );
}

interface FileChipProps {
  file: File;
  modality: Modality;
  previewUrl: string | null;
  onRemove: () => void;
}

function FileChip({ file, modality, previewUrl, onRemove }: FileChipProps) {
  const Icon =
    modality === 'image' || modality === 'audio' || modality === 'video'
      ? MODALITY_ICON[modality]
      : PaperclipIcon;
  const meta = [
    MODALITIES[modality].label,
    fileExtLabel(file.name),
    formatFileSize(file.size),
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <div className="search-file-chip" title={file.name}>
      {previewUrl ? (
        <img src={previewUrl} alt="" className="search-file-thumb" />
      ) : (
        <span className="search-file-icon">
          <Icon />
        </span>
      )}
      <span className="search-file-name">{file.name}</span>
      <span className="search-file-meta">{meta}</span>
      <button
        type="button"
        className="search-file-remove"
        aria-label="Убрать файл"
        onClick={onRemove}
      >
        <CloseIcon />
      </button>
    </div>
  );
}
