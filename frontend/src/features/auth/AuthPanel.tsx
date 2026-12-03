import React, { useState } from 'react';
import { apiRequest } from '../../api/client';

export const AuthPanel: React.FC<{ onAuthenticated: (token: string, shardId: string) => void }> = ({ onAuthenticated }) => {
  const [email, setEmail] = useState('customer@dce.io');
  const [password, setPassword] = useState('password123');
  const [error, setError] = useState('');

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    try {
      const resp = await apiRequest<{ access_token: string; user: { shard_id: string } }>('/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email, password }),
      });
      onAuthenticated(resp.access_token, resp.user.shard_id);
    } catch (err: any) {
      setError(err.message);
    }
  };

  return (
    <form onSubmit={handleLogin} style={{ display: 'flex', gap: 8, alignItems: 'center', padding: 12, background: '#f1f5f9', borderRadius: 8 }}>
      <input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email" />
      <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Password" />
      <button type="submit">Sign In</button>
      {error && <span style={{ color: '#dc2626', fontSize: '0.85rem' }}>{error}</span>}
    </form>
  );
};
