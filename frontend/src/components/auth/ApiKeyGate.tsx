import React, { useEffect, useState } from 'react';
import { KeyRound } from 'lucide-react';
import { getApiKey, setApiKey, onUnauthorized } from '../../api/authKey';
import api from '../../api/client';
import { Button } from '../shared/Button';
import { Input } from '../shared/Input';

/**
 * Full-screen key-entry gate. Wraps the whole app (outside the router
 * layout) so an unauthenticated visitor never sees any /api/*-backed UI —
 * just this form — until a valid key is stored.
 */
export const ApiKeyGate: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [locked, setLocked] = useState(() => !getApiKey());
  const [value, setValue] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);

  useEffect(() => onUnauthorized(() => setLocked(true)), []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const key = value.trim();
    if (!key) return;

    setChecking(true);
    setError(null);
    setApiKey(key);
    try {
      await api.get('/auth/apikey');
      setLocked(false);
    } catch {
      setError('That key was rejected — check the value and try again.');
    } finally {
      setChecking(false);
    }
  };

  if (!locked) return <>{children}</>;

  return (
    <div className="flex h-screen w-screen items-center justify-center bg-bg-primary px-4">
      <form
        onSubmit={handleSubmit}
        className="flex w-full max-w-sm flex-col gap-4 rounded-md border border-border bg-bg-secondary p-6"
      >
        <div className="flex flex-col items-center gap-2 text-center">
          <KeyRound size={24} className="text-accent" />
          <h1 className="text-lg font-semibold text-text-primary">Pageturnarr is locked</h1>
          <p className="text-sm text-text-tertiary leading-relaxed">
            Enter your API key to continue. On first run it's printed in the backend logs —
            look for "Generated new Pageturnarr API key".
          </p>
        </div>
        <Input
          type="password"
          autoFocus
          placeholder="API key"
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
        {error && <p className="text-sm text-accent-red">{error}</p>}
        <Button type="submit" variant="primary" loading={checking} disabled={!value.trim()}>
          Unlock
        </Button>
      </form>
    </div>
  );
};

export default ApiKeyGate;
