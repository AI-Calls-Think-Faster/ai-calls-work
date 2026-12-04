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
import { MEDIA_MODALITIES, MODALITIES, detectModalityFromFile } from '../config/modalities';
import { useVoiceRecorder, voiceSupported, type VoiceRecording } from '../hooks/useVoiceRecorder';
import { formatFileSize } from '../utils/format';
import {
  AudioIcon,
  ChevronRightIcon,
  CloseIcon,
  ImageIcon,
  PaperclipIcon,
  SearchIcon,
  SparkleIcon,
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
  query: string;
  file: File | null;
  activeQuery: string | null;
  enrichment: boolean;
  isLoading: boolean;
  validationError: string | null;
  onQueryChange: (value: string) => void;
  onFileChange: (file: File | null) => void;
  onSubmit: (input: SearchInput) => void;
}

export function SearchPanel({
  inputRef,
  query,
  file,
  activeQuery,
  enrichment,
  isLoading,
  validationError,
  onQueryChange,
  onFileChange,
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
      onFileChange(recording.file);
    },
    onError: setLocalError,
  });
  const chipsTrackRef = useRef<HTMLDivElement>(null);

  const detectedModality: Modality = file
    ? detectModalityFromFile(file) ?? 'image'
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

  const canSubmit = Boolean(query.trim() || file);

  const handleFormSubmit = (e: FormEvent) => {
    e.preventDefault();
    setLocalError(null);
    const trimmedQuery = query.trim();
    if (!canSubmit) {
      setLocalError('Введите текстовый запрос или прикрепите фото, аудио или видео.');
      return;
    }
    if (trimmedQuery.length > MAX_QUERY_LENGTH) {
      setLocalError(
        `Запрос слишком длинный (${trimmedQuery.length} симв.). Максимум — ${MAX_QUERY_LENGTH} символов.`,
      );
      return;
    }
    onSubmit({
      modality: detectedModality,
      query: trimmedQuery,
      file,
      enrichment,
    });
  };

  const handleChipClick = (chipQuery: string) => {
    setLocalError(null);
    onQueryChange(chipQuery);
    onFileChange(null);
    onSubmit({
      modality: 'text',
      query: chipQuery,
      file: null,
      enrichment,
    });
  };

  const scrollChipsRight = () => {
    chipsTrackRef.current?.scrollBy({ left: 320, behavior: 'smooth' });
  };

  const errorText = localError || validationError;

  return (
    <section className="ivi-container search-section" aria-label="Поиск фильмов и сериалов">
      <div className="search-title-row">
        <h1 className="search-h1">Поиск</h1>
        <span className="search-ai-pill">
          <SparkleIcon width={13} height={13} />
          AI-агент
        </span>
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
                  onChange={(e) => {
                    setLocalError(null);
                    onQueryChange(e.target.value);
                  }}
                  placeholder="Фильмы, сериалы, сюжет, настроение — текстом, голосом или файлом"
                  aria-label="Поисковый запрос"
                />

                <div className="search-input-actions">
                  <button
                    type="button"
                    className={`search-media-btn ${file && file !== voiceNote?.file ? 'search-media-btn--active' : ''}`}
                    title={`Прикрепить фото, аудио или видео до ${env.maxUploadMb} МБ`}
                    aria-label="Прикрепить файл"
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <PaperclipIcon />
                  </button>

                  {micAvailable && (
                    <button
                      type="button"
                      className={`search-media-btn ${voiceNote && file === voiceNote.file ? 'search-media-btn--active' : ''}`}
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
              <FileChip file={file} modality={detectedModality} previewUrl={previewUrl} onRemove={() => onFileChange(null)} />
            )}
            <span className="search-hint-line">
              Можно добавить текстовое уточнение в строку или нажать поиск сразу.
            </span>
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
              <span aria-hidden="true">{chip.icon}</span>
              <span>{chip.label}</span>
              {chip.tag && <span className="search-chip-tag">{chip.tag}</span>}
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

/** Чип файла: превью или значок, имя, «Фото · JPG · 1,2 МБ», «убрать». */
function FileChip({ file, modality, previewUrl, onRemove }: FileChipProps) {
  const Icon = modality === 'text' ? PaperclipIcon : MODALITY_ICON[modality];
  const meta = [MODALITIES[modality].label, fileExtLabel(file.name), formatFileSize(file.size)].filter(Boolean).join(' · ');
  return (
    <div className="search-file-chip" title={file.name}>
      {previewUrl ? (
        <img src={previewUrl} alt="" className="search-file-thumb" />
      ) : (
        <span className="search-file-icon"><Icon /></span>
      )}
      <span className="search-file-name">{file.name}</span>
      <span className="search-file-meta">{meta}</span>
      <button type="button" className="search-file-remove" aria-label="Убрать файл" onClick={onRemove}>
        <CloseIcon />
      </button>
    </div>
  );
}
