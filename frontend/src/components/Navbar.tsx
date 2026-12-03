import React from 'react';
import { UserRole } from '../types';

interface NavbarProps {
  activeRole: UserRole;
  onSelectRole: (role: UserRole) => void;
  routedShard: string;
}

export const Navbar: React.FC<NavbarProps> = ({ activeRole, onSelectRole, routedShard }) => {
  return (
    <header style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '16px 24px', background: '#0f172a', color: '#f8fafc' }}>
      <div>
        <strong style={{ fontSize: '1.15rem' }}>Distributed Commerce Engine</strong>
        <span style={{ marginLeft: 12, fontSize: '0.85rem', padding: '4px 8px', background: '#1e293b', borderRadius: 4, color: '#38bdf8' }}>
          Active Shard: {routedShard}
        </span>
      </div>
      <nav style={{ display: 'flex', gap: 10 }}>
        {(['customer', 'vendor', 'admin'] as UserRole[]).map((role) => (
          <button
            key={role}
            onClick={() => onSelectRole(role)}
            style={{
              padding: '6px 14px',
              borderRadius: 6,
              border: 'none',
              cursor: 'pointer',
              background: activeRole === role ? '#2563eb' : '#334155',
              color: '#fff',
              textTransform: 'capitalize',
            }}
          >
            {role} Console
          </button>
        ))}
      </nav>
    </header>
  );
};
