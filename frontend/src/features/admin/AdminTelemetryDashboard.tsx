import React, { useEffect, useState } from 'react';
import { apiRequest } from '../../api/client';
import { ReplicaTelemetry } from '../../types';

interface AdminTelemetryProps {
  token: string;
}

export const AdminTelemetryDashboard: React.FC<AdminTelemetryProps> = ({ token }) => {
  const [overview, setOverview] = useState<any>(null);
  const [exceptions, setExceptions] = useState<any[]>([]);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [error, setError] = useState('');

  const loadAdminTelemetry = async () => {
    if (!token) return;
    try {
      const [ov, exc, logs] = await Promise.all([
        apiRequest<any>('/admin/metrics/overview', {}, token),
        apiRequest<{ exceptions: any[] }>('/admin/payments/reconciliation', {}, token),
        apiRequest<{ audit_logs: any[] }>('/admin/audit-logs', {}, token),
      ]);
      setOverview(ov);
      setExceptions(exc.exceptions);
      setAuditLogs(logs.audit_logs);
    } catch (err: any) {
      setError(err.message);
    }
  };

  useEffect(() => {
    loadAdminTelemetry();
  }, [token]);

  return (
    <section style={{ padding: '16px 0', display: 'grid', gap: 20 }}>
      <h2>Administrator & Shard Telemetry Dashboard</h2>
      {error && <div style={{ color: '#dc2626' }}>{error}</div>}
      <button onClick={loadAdminTelemetry} style={{ width: 'fit-content', padding: '6px 12px' }}>
        Refresh Cluster Telemetry
      </button>

      {overview && (
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
          <div style={{ padding: 16, background: '#fff', border: '1px solid #cbd5e1', borderRadius: 8 }}>
            <h3>Shard Map (Version v{overview.shards?.version})</h3>
            <pre style={{ fontSize: '0.85rem', overflowX: 'auto' }}>{JSON.stringify(overview.shards, null, 2)}</pre>
          </div>
          <div style={{ padding: 16, background: '#fff', border: '1px solid #cbd5e1', borderRadius: 8 }}>
            <h3>Replication Lag & Replica Health</h3>
            {Object.entries(overview.replication || {}).map(([shardId, reps]) => (
              <div key={shardId} style={{ marginBottom: 12 }}>
                <strong>{shardId}</strong>
                <ul>
                  {(reps as ReplicaTelemetry[]).map((r) => (
                    <li key={r.replica_id}>
                      <code>{r.replica_id}</code>: {r.healthy ? 'HEALTHY' : 'UNHEALTHY'} | Lag: {r.lag_bytes}B ({r.lag_seconds}s) | Eligible: {String(r.eligible)}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </div>
      )}

      <div style={{ padding: 16, background: '#fff', border: '1px solid #cbd5e1', borderRadius: 8 }}>
        <h3>Payment Reconciliation Exceptions ({exceptions.length})</h3>
        {exceptions.length === 0 ? (
          <p>Zero un-reconciled payment state mismatches across shards.</p>
        ) : (
          <ul>
            {exceptions.map((ex) => (
              <li key={ex.payment_id}>
                Shard <code>{ex.shard_id}</code> | Order #{ex.order_id} | Internal: <strong>{ex.internal_status}</strong> vs Provider: <strong>{ex.provider_reported_status}</strong>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div style={{ padding: 16, background: '#fff', border: '1px solid #cbd5e1', borderRadius: 8 }}>
        <h3>Administrative Audit Log ({auditLogs.length})</h3>
        <ul>
          {auditLogs.map((log) => (
            <li key={log.id}>
              [{log.created_at}] Actor #{log.actor_id} ({log.actor_role}) performed <strong>{log.action}</strong> on {log.target_type}:{log.target_id}
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
};
