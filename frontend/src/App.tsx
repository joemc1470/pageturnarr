import { Routes, Route, Navigate } from 'react-router-dom';
import { Layout } from './components/layout/Layout';
import BooksByAuthor from './pages/BooksByAuthor';
import BooksLibrary from './pages/BooksLibrary';
import BooksWanted from './pages/BooksWanted';
import AuthorDetail from './pages/AuthorDetail';
import AudioLibrary from './pages/AudioLibrary';
import AudioAllTitles from './pages/AudioAllTitles';
import AudioWanted from './pages/AudioWanted';
import Activity from './pages/Activity';
import Calendar from './pages/Calendar';
import Settings from './pages/Settings';
import AddToLibrary from './pages/AddToLibrary';

/**
 * Routing — Sonarr/Radarr-shaped IA, all under ONE shared <Layout> (sidebar
 * + shared header via Outlet). Each media type has a symmetric trio:
 *   Library (author grid) · All Titles (flat grid) · Wanted (actionable queue)
 *
 * The old per-page TopBars and the Library-vs-Monitored split are gone; the
 * Monitored routes redirect into Library so existing links don't 404.
 */
function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<Navigate to="/books" replace />} />

        {/* Books */}
        <Route path="/books" element={<BooksByAuthor />} />
        <Route path="/books/all" element={<BooksLibrary />} />
        <Route path="/books/wanted" element={<BooksWanted />} />
        <Route path="/books/author/:id" element={<AuthorDetail />} />
        {/* Retired: Monitored folded into Library + Wanted. */}
        <Route path="/books/monitored" element={<Navigate to="/books" replace />} />
        <Route path="/books/search" element={<Navigate to="/books/wanted" replace />} />

        {/* Audio */}
        <Route path="/audio" element={<AudioLibrary />} />
        <Route path="/audio/all" element={<AudioAllTitles />} />
        <Route path="/audio/wanted" element={<AudioWanted />} />
        <Route path="/audio/monitored" element={<Navigate to="/audio" replace />} />
        <Route path="/audio/search" element={<Navigate to="/audio/wanted" replace />} />

        {/* Add to Library */}
        <Route path="/add" element={<AddToLibrary />} />

        {/* Global */}
        <Route path="/calendar" element={<Calendar />} />
        <Route path="/activity" element={<Activity />} />
        <Route path="/settings" element={<Settings />} />

        {/* 404 */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default App;
