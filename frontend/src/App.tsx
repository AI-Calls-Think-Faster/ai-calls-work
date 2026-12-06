import { useCallback, useEffect, useRef, useState } from 'react';
import { getDemoPreset, isValidDemoPresetKey } from './api/mock/mockSearch';
import type { Modality, NarrowingAnswer, SearchInput } from './api/types';
import { AuthScreen } from './components/AuthScreen';
import { Clarification } from './components/Clarification';
import { EmptyState } from './components/EmptyState';
import { ErrorState } from './components/ErrorState';
import { FilmReel } from './components/FilmReel';
import { Header } from './components/Header';
import { AlertIcon } from './components/Icons';
import { InputPipeline } from './components/InputPipeline';
import { NarrowingBar } from './components/NarrowingBar';
import { PipelineToggle } from './components/PipelineToggle';
import { SearchPanel } from './components/SearchPanel';
import { Sidebar } from './components/Sidebar';
import { TopCard } from './components/TopCard';
import { NoConfirmedNotice, UnverifiedCard } from './components/UnverifiedSection';
import { WatchHistoryModal } from './components/WatchHistoryModal';
import { env } from './config/env';
import { pickNextGreeting } from './config/greetings';
import { useDialogHistory, type SearchDialog } from './hooks/useDialogHistory';
import { useProfile } from './hooks/useProfile';
import { useSearch } from './hooks/useSearch';
import { useTheme } from './hooks/useTheme';
import { itemKey } from './utils/keys';
import './App.css';

function getActiveDemoKey(): string | null {
  if (!env.useMocks || typeof window === 'undefined') return null;
  const demo = new URLSearchParams(window.location.search).get('demo');
  return isValidDemoPresetKey(demo) ? demo : null;
}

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

  // Лента — и экран ожидания, и выдача. Живой поиск — своя лента (отыграет финал и встанет);
  // ответ из истории — лента, которая уже стоит.
  const reelKey =
    search.startedAt !== null
      ? `s${search.startedAt}`
      : search.data
        ? `r${search.data.request_id}`
        : 'none';
  const [settledReel, setSettledReel] = useState<string | null>(null);
  const [picked, setPicked] = useState<{ reel: string; key: string } | null>(null);
  const handleReelSettled = useCallback(() => setSettledReel(reelKey), [reelKey]);
  const handlePick = useCallback((key: string) => setPicked({ reel: reelKey, key }), [reelKey]);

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

  // Ответы сужения не меняют текст: тот же запрос уходит с новым набором ответов.
  const handleNarrowing = useCallback(
    (answers: NarrowingAnswer[]) => {
      void executeSearch(
        {
          modality: 'text',
          query: search.input?.query ?? '',
          file: null,
          linkUrl: null,
          narrowing: answers,
        },
        { appendToActive: true },
      );
    },
    [executeSearch, search.input],
  );

  const handleClarification = useCallback(
    (nextQuery: string, _optionId: string, narrowing?: NarrowingAnswer[]) => {
      if (narrowing) {
        handleNarrowing(narrowing);
        return;
      }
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
    [executeSearch, handleNarrowing, search.input],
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

  // Выдача — только у завершённого поиска: во время нового поиска data ещё прежняя.
  const result = search.status === 'success' ? data : null;
  const activeItems = result?.items ?? [];
  const unverifiedItems = result?.unverified_items ?? [];
  const hasResults = activeItems.length + unverifiedItems.length > 0;
  const settled = result !== null && settledReel === reelKey;
  const showReel = isLoading || (result !== null && (!settled || hasResults));
  // Вопрос сужения — ещё не выдача: «ничего не нашлось» под ним было бы неправдой.
  const askingNarrowing = Boolean(result?.clarification?.options.some((option) => option.narrowing));
  const showEmpty = settled && !hasResults && !askingNarrowing;

  const pickedKey = picked?.reel === reelKey ? picked.key : null;
  const selectedVerified =
    activeItems.find((item) => itemKey(item) === pickedKey) ??
    (pickedKey ? undefined : activeItems[0]);
  const selectedPartial = selectedVerified
    ? undefined
    : (unverifiedItems.find((item) => itemKey(item) === pickedKey) ?? unverifiedItems[0]);
  const selectedKey = selectedVerified
    ? itemKey(selectedVerified)
    : selectedPartial
      ? itemKey(selectedPartial)
      : null;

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

          {showReel && (
            <FilmReel
              key={reelKey}
              modality={search.input?.modality ?? 'text'}
              progress={search.progress}
              startedAt={search.startedAt}
              result={result}
              selectedKey={selectedKey}
              onSelect={handlePick}
              onSettled={handleReelSettled}
            />
          )}

          {search.status === 'error' &&
            search.error &&
            search.error.kind !== 'validation' && (
              <ErrorState error={search.error} onRetry={search.retry} />
            )}

          {settled && result && (
            <>
              {result.trace.watch_history_status === 'unavailable' && (
                <div className="ivi-container">
                  <div className="history-warning-banner" role="status">
                    <AlertIcon />
                    <span>
                      Не удалось учесть историю просмотров — показана базовая выдача.
                    </span>
                  </div>
                </div>
              )}

              {result.narrowing && (
                <NarrowingBar
                  state={result.narrowing}
                  isLoading={isLoading}
                  onChange={handleNarrowing}
                />
              )}

              {result.clarification && (
                <Clarification
                  clarification={result.clarification}
                  originalQuery={result.query}
                  isLoading={isLoading}
                  narrowing={result.narrowing}
                  onSelectClarification={handleClarification}
                />
              )}

              {showEmpty && <EmptyState emptyReason={result.empty_reason} />}

              {hasResults && (
                <section className="ivi-container reel-detail" aria-label="Почему подходит">
                  {activeItems.length === 0 && <NoConfirmedNotice />}
                  {selectedVerified && (
                    <TopCard key={itemKey(selectedVerified)} item={selectedVerified} />
                  )}
                  {selectedPartial && (
                    <UnverifiedCard key={itemKey(selectedPartial)} item={selectedPartial} />
                  )}
                </section>
              )}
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
