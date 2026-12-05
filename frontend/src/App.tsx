import { useCallback, useEffect, useRef, useState } from 'react';
import { getDemoPreset, isValidDemoPresetKey } from './api/mock/mockSearch';
import type { Modality, SearchInput, SearchResponse } from './api/types';
import { AuthScreen } from './components/AuthScreen';
import { Clarification } from './components/Clarification';
import { EmptyState } from './components/EmptyState';
import { ErrorState } from './components/ErrorState';
import { FilmReel } from './components/FilmReel';
import { Header } from './components/Header';
import { AlertIcon, ChevronRightIcon } from './components/Icons';
import { InputPipeline } from './components/InputPipeline';
import { PipelineToggle } from './components/PipelineToggle';
import { PosterCard } from './components/PosterCard';
import { SearchPanel } from './components/SearchPanel';
import { Sidebar } from './components/Sidebar';
import { TopCard } from './components/TopCard';
import { UnverifiedSection } from './components/UnverifiedSection';
import { WatchHistoryModal } from './components/WatchHistoryModal';
import { env } from './config/env';
import { pickNextGreeting } from './config/greetings';
import { useDialogHistory, type SearchDialog } from './hooks/useDialogHistory';
import { useProfile } from './hooks/useProfile';
import { useReducedMotion } from './hooks/useReducedMotion';
import { useSearch } from './hooks/useSearch';
import { useTheme } from './hooks/useTheme';
import { itemKey } from './utils/keys';
import './App.css';

function getActiveDemoKey(): string | null {
  if (!env.useMocks || typeof window === 'undefined') return null;
  const demo = new URLSearchParams(window.location.search).get('demo');
  return isValidDemoPresetKey(demo) ? demo : null;
}

/** Сколько держать финал киноленты перед выдачей. */
const REEL_FINALE_MS = 1700;

export default function App() {
  const inputRef = useRef<HTMLInputElement>(null!);
  const [query, setQuery] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [linkUrl, setLinkUrl] = useState<string | null>(null);
  const [greeting, setGreeting] = useState<string>(() => pickNextGreeting());
  const [isSidebarOpen, setIsSidebarOpen] = useState(() => !getActiveDemoKey());
  // Ход поиска сам не открывается — только кнопкой под поисковиком.
  const [isPipelineOpen, setIsPipelineOpen] = useState(false);
  const [isWatchHistoryOpen, setIsWatchHistoryOpen] = useState(false);

  const { theme, toggleTheme } = useTheme();
  const profile = useProfile();
  const accountKey = profile.activeProfile?.id ?? 'guest';
  const dialogs = useDialogHistory(accountKey);
  const search = useSearch();
  const demoAppliedRef = useRef(false);
  const reducedMotion = useReducedMotion();

  // Финал киноленты: ответ пришёл, но выдачу показываем через миг — чтобы было видно,
  // какие кадры совпали, а какие вырезаны. Считаем прямо в рендере: эффект дал бы коммит
  // без ленты, и она перемонтировалась бы с пустой плёнкой.
  const [reelFinale, setReelFinale] = useState<SearchResponse | null>(null);
  const [prevStatus, setPrevStatus] = useState(search.status);
  if (prevStatus !== search.status) {
    setPrevStatus(search.status);
    const hadFrames = Boolean(
      search.progress.preview?.candidates.length || search.progress.retrieval?.candidates?.length,
    );
    setReelFinale(
      prevStatus === 'loading' && search.status === 'success' && search.data && hadFrames && !reducedMotion
        ? search.data
        : null,
    );
  }
  useEffect(() => {
    if (!reelFinale) return undefined;
    const timer = window.setTimeout(() => setReelFinale(null), REEL_FINALE_MS);
    return () => window.clearTimeout(timer);
  }, [reelFinale]);

  useEffect(() => {
    if (demoAppliedRef.current) return;
    const preset = getDemoPreset(getActiveDemoKey());
    if (!preset) return;
    demoAppliedRef.current = true;
    setQuery(preset.query);
    search.restore(
      {
        modality: 'text',
        query: preset.query,
        file: null,
        linkUrl: null,
        watchedKeys: [],
        hasProfile: false,
        profileId: null,
      },
      preset.response,
    );
  }, [search]);

  const focusSearch = useCallback(() => {
    inputRef.current?.focus();
  }, []);

  const executeSearch = useCallback(
    async (
      rawInput: Omit<SearchInput, 'watchedKeys' | 'hasProfile'>,
      options?: { appendToActive?: boolean; watchedOverride?: string[] },
    ) => {
      const effectiveWatched = options?.watchedOverride ?? profile.watchedKeys;
      const fullInput: SearchInput = {
        ...rawInput,
        watchedKeys: effectiveWatched,
        hasProfile: Boolean(profile.activeProfile),
        profileId: profile.activeProfile?.id,
      };
      const result = await search.run(fullInput);
      if (result) {
        dialogs.recordSearchTurn(
          {
            query: result.query || rawInput.query,
            modality: rawInput.modality,
            linkUrl: rawInput.linkUrl ?? null,
            response: result,
          },
          { appendToActive: options?.appendToActive },
        );
      }
    },
    [dialogs, profile.activeProfile, profile.watchedKeys, search],
  );

  const handleSubmit = useCallback(
    (input: SearchInput) => {
      void executeSearch(input);
    },
    [executeSearch],
  );

  const handleNewSearch = useCallback(() => {
    setQuery('');
    setFile(null);
    setLinkUrl(null);
    setGreeting((prev) => pickNextGreeting(prev));
    dialogs.clearActiveDialog();
    search.reset();
    focusSearch();
  }, [dialogs, focusSearch, search]);

  const handleSelectDialog = useCallback(
    (dialog: SearchDialog) => {
      const lastTurn = dialog.turns[dialog.turns.length - 1];
      if (!lastTurn) return;
      dialogs.selectDialog(dialog.id);
      const restoredQuery =
        lastTurn.linkUrl && !lastTurn.query.includes(lastTurn.linkUrl)
          ? lastTurn.query
            ? `${lastTurn.linkUrl} ${lastTurn.query}`
            : lastTurn.linkUrl
          : lastTurn.query;
      setQuery(restoredQuery);
      setFile(null);
      setLinkUrl(null);
      search.restore(
        {
          modality: lastTurn.modality,
          query: lastTurn.query,
          file: null,
          linkUrl: lastTurn.linkUrl ?? null,
          watchedKeys: profile.watchedKeys,
          hasProfile: Boolean(profile.activeProfile),
          profileId: profile.activeProfile?.id,
        },
        lastTurn.response,
      );
    },
    [dialogs, profile.activeProfile, profile.watchedKeys, search],
  );

  const handleClarification = useCallback(
    (nextQuery: string) => {
      setQuery(nextQuery);
      void executeSearch(
        {
          modality: search.input?.modality ?? 'text',
          query: nextQuery,
          file: search.input?.file ?? null,
          linkUrl: search.input?.linkUrl ?? null,
        },
        { appendToActive: true },
      );
    },
    [executeSearch, search.input],
  );

  // Другой аккаунт — чистый экран: запрос и выдача прежнего входа ему не принадлежат.
  const prevAccountRef = useRef(accountKey);
  useEffect(() => {
    if (prevAccountRef.current === accountKey) return;
    prevAccountRef.current = accountKey;
    setQuery('');
    setFile(null);
    setLinkUrl(null);
    search.reset();
  }, [accountKey, search]);

  // В том же аккаунте изменилась история просмотров — пересчитать выдачу с её учётом.
  const prevWatchedSignatureRef = useRef<string>('');
  const watchedSignature = `${accountKey}:${profile.watchedKeys.join(',')}`;

  useEffect(() => {
    if (profile.historyLoading) return;
    if (prevWatchedSignatureRef.current === watchedSignature) return;
    const previous = prevWatchedSignatureRef.current;
    prevWatchedSignatureRef.current = watchedSignature;
    if (previous === '' || !previous.startsWith(`${accountKey}:`)) return;

    if (search.status === 'success' && search.input) {
      void search.run({
        ...search.input,
        watchedKeys: profile.watchedKeys,
        hasProfile: Boolean(profile.activeProfile),
        profileId: profile.activeProfile?.id,
      });
    }
  }, [profile.activeProfile, profile.historyLoading, profile.watchedKeys, search, watchedSignature]);

  if (profile.authMode === 'auth_screen') {
    return (
      <AuthScreen
        authNotice={profile.authNotice}
        theme={theme}
        onToggleTheme={toggleTheme}
        onClearNotice={profile.clearAuthNotice}
        onLoginWithCredentials={profile.loginWithCredentials}
        onRegisterWithCredentials={profile.registerWithCredentials}
        onRequestResetCode={profile.requestResetCode}
        onVerifyResetCode={profile.verifyResetCode}
        onCompletePasswordReset={profile.completePasswordReset}
        onContinueGuest={profile.continueAsGuest}
      />
    );
  }

  const data = search.data;
  const isLoading = search.status === 'loading';
  const loadingModality: Modality | null =
    isLoading && search.input ? search.input.modality : null;
  const hasPipeline = Boolean(loadingModality || data);

  const activeItems = data?.items ?? [];
  const topItems = activeItems.slice(0, 3);
  const moreItems = activeItems.slice(3);
  const unverifiedItems = data?.unverified_items ?? [];
  const showEmpty =
    search.status === 'success' &&
    data !== null &&
    activeItems.length === 0 &&
    unverifiedItems.length === 0;

  const validationError =
    search.status === 'error' && search.error?.kind === 'validation'
      ? search.error.message
      : null;

  return (
    <div className="app-layout">
      <Sidebar
        isOpen={isSidebarOpen}
        dialogs={dialogs.dialogs}
        activeDialogId={dialogs.activeDialogId}
        onNewSearch={handleNewSearch}
        onSelectDialog={handleSelectDialog}
        onDeleteDialog={dialogs.deleteDialog}
        onClearAll={dialogs.clearAllDialogs}
        onCloseMobile={() => setIsSidebarOpen(false)}
      />

      <div className="app-content">
        <Header
          isSidebarOpen={isSidebarOpen}
          theme={theme}
          activeProfile={profile.activeProfile}
          watchedCount={profile.watchedItems.length}
          onToggleSidebar={() => setIsSidebarOpen((prev) => !prev)}
          onToggleTheme={toggleTheme}
          onOpenWatchHistory={() => setIsWatchHistoryOpen(true)}
          onLogout={profile.logout}
          onOpenAuth={profile.openAuthScreen}
        />

        <main className="app-main">
          <SearchPanel
            inputRef={inputRef}
            greeting={greeting}
            query={query}
            file={file}
            linkUrl={linkUrl}
            isLoading={isLoading}
            validationError={validationError}
            onQueryChange={setQuery}
            onFileChange={setFile}
            onLinkChange={setLinkUrl}
            onSubmit={handleSubmit}
          />

          {hasPipeline && (
            <PipelineToggle
              isOpen={isPipelineOpen}
              isLoading={isLoading}
              modality={search.input?.modality ?? null}
              progress={search.progress}
              startedAt={search.startedAt}
              response={isLoading ? null : data}
              onToggle={() => setIsPipelineOpen((prev) => !prev)}
            />
          )}

          {(isLoading || reelFinale) && (
            <FilmReel
              key={search.startedAt ?? 0}
              modality={search.input?.modality ?? 'text'}
              progress={search.progress}
              startedAt={search.startedAt}
              result={reelFinale}
            />
          )}

          {search.status === 'error' &&
            search.error &&
            search.error.kind !== 'validation' && (
              <ErrorState error={search.error} onRetry={search.retry} />
            )}

          {!isLoading && !reelFinale && data && (
            <>
              {data.trace.watch_history_status === 'unavailable' && (
                <div className="ivi-container">
                  <div className="history-warning-banner" role="status">
                    <AlertIcon />
                    <span>
                      Не удалось учесть историю просмотров — показана базовая выдача.
                    </span>
                  </div>
                </div>
              )}

              {data.clarification && (
                <Clarification
                  clarification={data.clarification}
                  originalQuery={data.query}
                  isLoading={isLoading}
                  onSelectClarification={handleClarification}
                />
              )}

              {showEmpty && <EmptyState emptyReason={data.empty_reason} />}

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
                  </div>

                  <div
                    className={`top3-grid ${
                      topItems.length === 1
                        ? 'top3-grid--count-1'
                        : topItems.length === 2
                          ? 'top3-grid--count-2'
                          : ''
                    }`.trim()}
                  >
                    {topItems.map((item) => (
                      <TopCard key={itemKey(item)} item={item} />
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
                      </div>

                      <div className="more-grid">
                        {moreItems.map((item) => (
                          <PosterCard key={itemKey(item)} item={item} />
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
      </div>

      <InputPipeline
        isOpen={isPipelineOpen}
        response={isLoading ? null : data}
        loadingModality={loadingModality}
        loadingQuery={search.input?.query ?? ''}
        progress={search.progress}
        startedAt={search.startedAt}
        onClose={() => setIsPipelineOpen(false)}
      />

      <WatchHistoryModal
        isOpen={isWatchHistoryOpen}
        profile={profile.activeProfile}
        items={profile.watchedItems}
        onClose={() => setIsWatchHistoryOpen(false)}
        onAdd={profile.addWatched}
        onRemove={profile.removeWatched}
      />
    </div>
  );
}
