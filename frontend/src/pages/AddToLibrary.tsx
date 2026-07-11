import React from 'react';
import { useNavigate } from 'react-router-dom';
import { AddPanel } from '../components/shared/add/AddPanel';
import { usePageHeader } from '../components/layout/LayoutContext';

/**
 * /add — the canonical full-page Add-to-Library flow. Both this page and the
 * <AddDialog> opened from the Library headers render the same <AddPanel>, so
 * the OpenLibrary search/add logic lives in exactly one place.
 */
export const AddToLibrary: React.FC = () => {
  const navigate = useNavigate();
  // The page has its own search input — suppress the global header search here.
  usePageHeader({ title: 'Add to Library', hideSearch: true }, []);

  return (
    <div className="p-6">
      <AddPanel onAuthorAdded={(authorId) => navigate(`/books/author/${authorId}`)} />
    </div>
  );
};

export default AddToLibrary;
