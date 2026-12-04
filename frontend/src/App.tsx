import { useCallback, useRef, useState } from 'react';
import type { Modality, SearchInput } from './api/types';
import { Clarification } from './components/Clarification';
import { CompareView } from './components/CompareView';
import { EmptyState } from './components/EmptyState';
import { ErrorState } from './components/ErrorState';
import { ExpertPanel } from './components/ExpertPanel';
import { Header } from './components/Header';
import { ChevronRightIcon } from './components/Icons';
import { InputPipeline } from './components/InputPipeline';
import { Interpretation } from './components/Interpretation';
import { PosterCard } from './components/PosterCard';
import { SearchPanel } from './components/SearchPanel';
import { Skeletons } from './components/Skeletons';
import { TopCard } from './components/TopCard';
import { UnverifiedSection } from './components/UnverifiedSection';
import { useCompare } from './hooks/useCompare';
import { useSearch } from './hooks/useSearch';
import { itemKey } from './utils/keys';
import './App.css';

const FORMAT_TILES = [
  { title: 'Текст', desc: 'Фильтры, сюжет, настроение или смешанные условия' },
  { title: 'Фото / кадр', desc: 'Vision → описание сцены → подбор по каталогу' },
  { title: 'Аудио / голос', desc: 'Whisper-расшифровка и поиск по смыслу' },
  { title: 'Видеоролик', desc: 'Whisper + Vision → единый запрос к каталогу' },
];

export default function App() {
  const inputRef = useRef<HTMLInputElement>(null!);
  const [query, setQuery] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [enrichment, setEnrichment] = useState(true);
  const [isExpertOpen, setIsExpertOpen] = useState(false);

  const search = useSearch();
  const compare = useCompare();

  const focusSearch = useCallback(() => {
    inputRef.current?.focus();
  }, []);

  const handleSubmit = useCallback(
    (input: SearchInput) => {
      void search.run(input);
    },
    [search],
  );

  const handleLogoClick = useCallback(() => {
    setQuery('');
    setFile(null);
    search.reset();
    compare.closeCompare();
    focusSearch();
  }, [compare, focusSearch, search]);

  const handleSelectExample = useCallback(
    (exampleQuery: string) => {
      setQuery(exampleQuery);
      setFile(null);
      void search.run({
        modality: 'text',
        query: exampleQuery,
        file: null,
        enrichment,
      });
    },
    [enrichment, search],
  );

  const handleClarification = useCallback(
    (nextQuery: string) => {
      setQuery(nextQuery);
      void search.run({
        modality: search.input?.modality ?? 'text',
        query: nextQuery,
        file: search.input?.file ?? null,
        enrichment,
      });
    },
    [enrichment, search],
  );

  const handleToggleEnrichment = useCallback(
    (next: boolean) => {
      setEnrichment(next);
      if (search.input) {
        void search.run({ ...search.input, enrichment: next });
      }
    },
    [search],
  );

  const handleCompare = useCallback(() => {
    if (search.input) {
      void compare.runCompare(search.input);
    }
  }, [compare, search.input]);

  const data = search.data;
  const isLoading = search.status === 'loading';
  const loadingModality: Modality | null =
    isLoading && search.input ? search.input.modality : null;

  const activeItems = data?.items ?? [];
  const topItems = activeItems.slice(0, 3);
  const moreItems = activeItems.slice(3);
  const unverifiedItems = data?.unverified_items ?? [];
  const showEmpty =
    search.status === 'success' &&
    data !== null &&
    activeItems.length === 0 &&
    unverifiedItems.length === 0;

  const activeDiffMap =
    compare.status === 'success' && compare.diffMap.size > 0
      ? compare.diffMap
      : undefined;

  const validationError =
    search.status === 'error' && search.error?.kind === 'validation'
      ? search.error.message
      : null;

  return (
    <div className="app-shell">
      <Header
        onLogoClick={handleLogoClick}
        onFocusSearch={focusSearch}
        onOpenExpert={() => setIsExpertOpen(true)}
      />

      <main className="app-main">
        <SearchPanel
          inputRef={inputRef}
          query={query}
          file={file}
          activeQuery={search.input?.query ?? null}
          enrichment={enrichment}
          isLoading={isLoading}
          validationError={validationError}
          onQueryChange={setQuery}
          onFileChange={setFile}
          onSubmit={handleSubmit}
        />

        {search.status === 'idle' && (
          <section className="ivi-container idle-welcome" aria-label="Возможности поиска">
            <div className="idle-card">
              <div>
                <h2 className="idle-title">
                  Подбор по каталогу с проверкой каждого условия
                </h2>
                <p className="idle-lead">
                  Агент выбирает дешёвые фильтры по SQLite, смысловой поиск или
                  гибридный маршрут с внешним обогащением — и показывает, почему
                  каждая рекомендация подходит.
                </p>
              </div>

              <div className="idle-formats">
                {FORMAT_TILES.map((tile) => (
                  <div key={tile.title} className="idle-format-tile">
                    <span className="idle-format-title">{tile.title}</span>
                    <span className="idle-format-desc">{tile.desc}</span>
                  </div>
                ))}
              </div>
            </div>
          </section>
        )}

        {isLoading && (
          <>
            <InputPipeline analysis={null} loadingModality={loadingModality} />
            <Skeletons />
          </>
        )}

        {search.status === 'error' &&
          search.error &&
          search.error.kind !== 'validation' && (
            <ErrorState error={search.error} onRetry={search.retry} />
          )}

        {!isLoading && data && (
          <>
            <InputPipeline
              analysis={data.input_analysis}
              loadingModality={null}
            />

            <Interpretation interpretation={data.interpretation} />

            {data.clarification && (
              <Clarification
                clarification={data.clarification}
                originalQuery={data.query}
                isLoading={isLoading}
                onSelectClarification={handleClarification}
              />
            )}

            {showEmpty && (
              <EmptyState
                emptyReason={data.empty_reason}
                onSelectExample={handleSelectExample}
              />
            )}

            {activeItems.length > 0 && (
              <section className="ivi-container results-section" aria-label="Результаты поиска">
                <div className="ivi-section-heading">
                  <h2 className="ivi-section-title">
                    <span>Лучшие совпадения</span>
                    <ChevronRightIcon
                      width={20}
                      height={20}
                      className="ivi-section-chevron"
                    />
                  </h2>
                  <span className="ivi-section-count">
                    {activeItems.length} в выдаче
                  </span>
                </div>

                <div className="top3-grid">
                  {topItems.map((item) => (
                    <TopCard
                      key={itemKey(item)}
                      item={item}
                      diff={activeDiffMap?.get(itemKey(item))}
                    />
                  ))}
                </div>

                {moreItems.length > 0 && (
                  <>
                    <div className="ivi-section-heading">
                      <h2 className="ivi-section-title">
                        <span>Ещё по запросу</span>
                        <ChevronRightIcon
                          width={20}
                          height={20}
                          className="ivi-section-chevron"
                        />
                      </h2>
                      <span className="ivi-section-count">{moreItems.length}</span>
                    </div>

                    <div className="more-grid">
                      {moreItems.map((item) => (
                        <PosterCard
                          key={itemKey(item)}
                          item={item}
                          diff={activeDiffMap?.get(itemKey(item))}
                        />
                      ))}
                    </div>
                  </>
                )}
              </section>
            )}

            <UnverifiedSection
              items={unverifiedItems}
              noConfirmedItems={activeItems.length === 0}
            />
          </>
        )}
      </main>

      <ExpertPanel
        isOpen={isExpertOpen}
        enrichment={enrichment}
        data={data}
        hasActiveQuery={Boolean(search.input)}
        isComparing={compare.status === 'loading'}
        onOpen={() => setIsExpertOpen(true)}
        onClose={() => setIsExpertOpen(false)}
        onToggleEnrichment={handleToggleEnrichment}
        onCompare={handleCompare}
      />

      <CompareView
        isOpen={compare.isOpen}
        status={compare.status}
        before={compare.before}
        after={compare.after}
        error={compare.error}
        diffMap={compare.diffMap}
        onClose={compare.closeCompare}
        onRetry={handleCompare}
      />
    </div>
  );
}
