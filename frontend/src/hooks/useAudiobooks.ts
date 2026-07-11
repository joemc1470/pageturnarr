// Re-exports the audiobooks hook and types from the unified useBooks module.
// (MOCK_AUDIOBOOKS removed — the Wanted/Search pages were rebuilt against
// the live API in the Monitored page rewrite.)
export { useAudioBooks as useAudiobooks } from './useBooks';
export type { AudioBook } from './useBooks';
