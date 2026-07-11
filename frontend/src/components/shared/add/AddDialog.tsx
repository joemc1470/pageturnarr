import React from 'react';
import { useNavigate } from 'react-router-dom';
import { Modal } from '../Modal';
import { AddPanel } from './AddPanel';

interface AddDialogProps {
  isOpen: boolean;
  onClose: () => void;
  /** Which Add tab opens first — Library passes its own media. */
  defaultType?: 'books' | 'audiobooks' | 'authors';
}

/**
 * Modal wrapper around the canonical <AddPanel>. This is what the "Add"
 * button in the Library headers opens, replacing the embedded Add panels
 * that used to live inside the (now retired) Monitored pages. Same search +
 * add flow as the full /add page — zero duplicated OpenLibrary logic.
 *
 * Uses the shared Modal's titled header (calm slide-over, neutral tokens)
 * instead of a hand-rolled heading, so the chrome matches the rest of the app.
 */
export const AddDialog: React.FC<AddDialogProps> = ({ isOpen, onClose, defaultType = 'books' }) => {
  const navigate = useNavigate();

  return (
    <Modal isOpen={isOpen} onClose={onClose} title="Add to Library" width="max-w-2xl">
      <AddPanel
        compact
        defaultType={defaultType}
        onAuthorAdded={(authorId) => {
          onClose();
          // Drop into the author's bibliography so opt-outs are immediate.
          setTimeout(() => navigate(`/books/author/${authorId}`), 150);
        }}
      />
    </Modal>
  );
};

export default AddDialog;
