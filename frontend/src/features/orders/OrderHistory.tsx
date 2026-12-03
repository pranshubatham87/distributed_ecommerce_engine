import React from 'react';
import { Order } from '../../types';

export const OrderHistory: React.FC<{ orders: Order[] }> = ({ orders }) => {
  return (
    <section>
      <h2>Customer Orders (Read-After-Write Consistent)</h2>
      {orders.map((o) => (
        <div key={o.global_order_uid} style={{ border: '1px solid #e2e8f0', padding: 12, marginBottom: 8, borderRadius: 6 }}>
          <div>
            <strong>{o.global_order_uid}</strong> — Status: <span>{o.status}</span>
          </div>
          <small>
            Shard: <code>{o.shard_id}</code> | Served by: <code>{o.routed_node}</code> | Total: ${(o.total_cents / 100).toFixed(2)}
          </small>
        </div>
      ))}
    </section>
  );
};
