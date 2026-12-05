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
import { EXAMPLE_QUERIES } from '../config/exampleQueries';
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
  ChevronRightIcon,
  CloseIcon,
  ImageIcon,
  LinkIcon,
  PaperclipIcon,
  SearchIcon,
  VideoIcon,
} from './Icons';
import { VoiceNote, VoiceRecorderBar } from './Voice';
import './SearchPanel.css';

// Одна скрепка на все виды медиа: тип определяется по файлу.
const ACCEPT_ALL = MEDIA_MODALITIES.map((m) => MODALITIES[m].accept).join(',');
const MODALITY_ICON = { image: ImageIcon, audio: AudioIcon, video: VideoIcon } as const;
const SAMPLE_VIDEO_LINK = 'https://youtube.com/shorts/dQw4w9WgXcQ';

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
  activeQuery: string | null;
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
  activeQuery,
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
  const [showLinkInput, setShowLinkInput] = useState(false);
  const [linkDraft, setLinkDraft] = useState('');

  const fileInputRef = useRef<HTMLInputElement>(null);
  const linkFieldRef = useRef<HTMLInputElement>(null);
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
  const chipsTrackRef = useRef<HTMLDivElement>(null);

  const inlineLinkMatch = !file && !linkUrl ? detectVideoLink(query, false) : null;

  const detectedModality: Modality = linkUrl
    ? 'link'
    : file
      ? detectModalityFromFile(file) ?? 'image'
      : inlineLinkMatch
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

  useEffect(() => {
    if (showLinkInput) {
      linkFieldRef.current?.focus();
    }
  }, [showLinkInput]);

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
    setShowLinkInput(false);
    onFileChange(candidate);
  };

  const handleFileInput = (e: ChangeEvent<HTMLInputElement>) => {
    const selected = e.target.files?.[0] ?? null;
    acceptAndSetFile(selected);
    e.target.value = '';
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    if (recorder.recording) return;
    const dropped = e.dataTransfer.files?.[0] ?? null;
    if (dropped) {
      acceptAndSetFile(dropped);
    }
  };

  const attachLinkFromDraft = (raw: string) => {
    setLocalError(null);
    const detected = detectVideoLink(raw, true);
    if (!detected) {
      setLocalError(
        'Укажите корректную ссылку (например, на TikTok, YouTube Shorts или VK Видео).',
      );
      return;
    }
    onFileChange(null);
    onLinkChange(detected.url);
    setLinkDraft('');
    setShowLinkInput(false);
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
        ? trimmedQuery.replace(inlineLinkMatch.url, '').trim()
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

  const handleChipClick = (chipQuery: string) => {
    setLocalError(null);
    onQueryChange(chipQuery);
    onFileChange(null);
    onLinkChange(null);
    setShowLinkInput(false);
    onSubmit({
      modality: 'text',
      query: chipQuery,
      file: null,
      linkUrl: null,
    });
  };

  const scrollChipsRight = () => {
    chipsTrackRef.current?.scrollBy({ left: 320, behavior: 'smooth' });
  };

  const errorText = localError || validationError;
  const attachedLinkInfo = linkUrl ? detectVideoLink(linkUrl, true) : null;

  return (
    <section className="ivi-container search-section" aria-label="Поиск фильмов и сериалов">
      <div className="search-title-row">
        <h1 className="search-h1">{greeting}</h1>
      </div>

      <div className="search-form-wrap">
        <form onSubmit={handleFormSubmit} noValidate>
          <div
            className={`search-input-shell ${isDragging ? 'search-input-shell--drag' : ''}`}
            onDragOver={(e) => {
              if (recorder.recording || !e.dataTransfer.types.includes('Files')) return;
              e.preventDefault();
              setIsDragging(true);
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={handleDrop}
          >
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
                    onQueryChange(e.target.value);
                  }}
                  placeholder="Фильм, настроение, описание сцены или ссылка на ролик…"
                  aria-label="Поисковый запрос"
                />

                <div className="search-input-actions">
                  <button
                    type="button"
                    className={`search-media-btn ${
                      showLinkInput || Boolean(linkUrl) ? 'search-media-btn--active' : ''
                    }`}
                    title="Вставить ссылку на ролик (TikTok, Shorts, VK Видео)"
                    aria-label="Вставить ссылку на ролик"
                    aria-expanded={showLinkInput}
                    onClick={() => {
                      setLocalError(null);
                      setShowLinkInput((prev) => !prev);
                    }}
                  >
                    <LinkIcon />
                  </button>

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

        {showLinkInput && (
          <div className="search-link-bar" role="region" aria-label="Поиск по ссылке на ролик">
            <LinkIcon className="search-link-bar-icon" />
            <input
              ref={linkFieldRef}
              type="url"
              className="search-link-input"
              value={linkDraft}
              onChange={(e) => setLinkDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  attachLinkFromDraft(linkDraft);
                } else if (e.key === 'Escape') {
                  setShowLinkInput(false);
                }
              }}
              placeholder="Ссылка на TikTok, YouTube Shorts или VK Видео…"
              aria-label="URL ролика"
            />
            <button
              type="button"
              className="search-link-sample-btn"
              onClick={() => attachLinkFromDraft(SAMPLE_VIDEO_LINK)}
            >
              Пример Shorts
            </button>
            <button
              type="button"
              className="search-link-apply-btn"
              onClick={() => attachLinkFromDraft(linkDraft)}
            >
              Прикрепить
            </button>
          </div>
        )}

        {(file || linkUrl || inlineLinkMatch) && (
          <div className="search-attachment-row">
            {linkUrl && attachedLinkInfo && (
              <div className="search-file-chip" title={linkUrl}>
                <span className="search-file-icon">
                  <LinkIcon />
                </span>
                <span className="search-file-name">{linkUrl}</span>
                <span className="search-file-meta">{attachedLinkInfo.platform}</span>
                <button
                  type="button"
                  className="search-file-remove"
                  aria-label="Убрать ссылку"
                  onClick={() => onLinkChange(null)}
                >
                  <CloseIcon />
                </button>
              </div>
            )}

            {!linkUrl && inlineLinkMatch && (
              <div className="search-link-detected">
                <LinkIcon />
                <span>
                  Распознана ссылка {inlineLinkMatch.platform} — будет запущен поиск фильма по фрагменту
                </span>
              </div>
            )}

            {file &&
              (voiceNote && voiceNote.file === file ? (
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
              ))}
          </div>
        )}

        {errorText && (
          <p className="search-helper-error" role="alert">
            {errorText}
          </p>
        )}
      </div>

      <div className="search-chips-wrap">
        <div ref={chipsTrackRef} className="search-chips-track">
          {EXAMPLE_QUERIES.map((chip) => (
            <button
              key={chip.id}
              type="button"
              className={`search-chip ${activeQuery === chip.query ? 'search-chip--active' : ''}`}
              onClick={() => handleChipClick(chip.query)}
            >
              <span>{chip.label}</span>
            </button>
          ))}
        </div>

        <button
          type="button"
          className="search-chips-scroll-btn"
          aria-label="Прокрутить подсказки вправо"
          onClick={scrollChipsRight}
        >
          <ChevronRightIcon />
        </button>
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
