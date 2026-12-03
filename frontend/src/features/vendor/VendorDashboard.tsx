import React, { useEffect, useState } from 'react';
import { apiRequest } from '../../api/client';
import { Product } from '../../types';

interface VendorDashboardProps {
  token: string;
}

export const VendorDashboard: React.FC<VendorDashboardProps> = ({ token }) => {
  const [products, setProducts] = useState<Product[]>([]);
  const [inventory, setInventory] = useState<Array<{ product_id: number; sku: string; name: string; stock: number; reserved: number; version: number }>>([]);
  const [sales, setSales] = useState<{ total_order_lines: number; delivered_lines: number; gross_revenue_cents: number } | null>(null);
  const [sku, setSku] = useState('VEND-SKU-100');
  const [name, setName] = useState('High-Availability NVMe Controller');
  const [priceCents, setPriceCents] = useState(18500);
  const [initialStock, setInitialStock] = useState(25);
  const [statusMsg, setStatusMsg] = useState('');

  const refreshVendorData = async () => {
    if (!token) return;
    try {
      const [prodRes, invRes, salesRes] = await Promise.all([
        apiRequest<{ items: Product[] }>('/vendor/products', {}, token),
        apiRequest<{ inventory: Array<{ product_id: number; sku: string; name: string; stock: number; reserved: number; version: number }> }>('/vendor/inventory', {}, token),
        apiRequest<{ total_order_lines: number; delivered_lines: number; gross_revenue_cents: number }>('/vendor/reports/sales', {}, token),
      ]);
      setProducts(prodRes.items);
      setInventory(invRes.inventory);
      setSales(salesRes);
    } catch (err: any) {
      setStatusMsg(err.message);
    }
  };

  useEffect(() => {
    refreshVendorData();
  }, [token]);

  const handleCreateProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiRequest('/vendor/products', {
        method: 'POST',
        body: JSON.stringify({ sku, name, price_cents: Number(priceCents), initial_stock: Number(initialStock) }),
      }, token);
      setStatusMsg(`Created product ${sku}`);
      refreshVendorData();
    } catch (err: any) {
      setStatusMsg(err.message);
    }
  };

  const handleOptimisticPriceBump = async (p: Product) => {
    try {
      await apiRequest(`/vendor/products/${p.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ price_cents: p.price_cents + 500, expected_version: p.version }),
      }, token);
      setStatusMsg(`Updated product #${p.id} using optimistic lock version ${p.version}`);
      refreshVendorData();
    } catch (err: any) {
      setStatusMsg(`Optimistic Lock Error: ${err.message}`);
    }
  };

  return (
    <section style={{ padding: '16px 0', display: 'grid', gap: 20 }}>
      <h2>Vendor Operations Console (Optimistic Locking & Stock Reservations)</h2>
      {statusMsg && <div style={{ padding: 10, background: '#e0f2fe', borderRadius: 6 }}>{statusMsg}</div>}

      {sales && (
        <div style={{ display: 'flex', gap: 16 }}>
          <div style={{ padding: 14, background: '#fff', border: '1px solid #cbd5e1', borderRadius: 8 }}>
            <strong>Assigned Order Lines:</strong> {sales.total_order_lines}
          </div>
          <div style={{ padding: 14, background: '#fff', border: '1px solid #cbd5e1', borderRadius: 8 }}>
            <strong>Delivered Lines:</strong> {sales.delivered_lines}
          </div>
          <div style={{ padding: 14, background: '#fff', border: '1px solid #cbd5e1', borderRadius: 8 }}>
            <strong>Gross Revenue:</strong> ${(sales.gross_revenue_cents / 100).toFixed(2)}
          </div>
        </div>
      )}

      <form onSubmit={handleCreateProduct} style={{ display: 'flex', gap: 10, flexWrap: 'wrap', padding: 16, background: '#fff', border: '1px solid #cbd5e1', borderRadius: 8 }}>
        <input value={sku} onChange={(e) => setSku(e.target.value)} placeholder="SKU" />
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Product Name" />
        <input type="number" value={priceCents} onChange={(e) => setPriceCents(Number(e.target.value))} placeholder="Price (cents)" />
        <input type="number" value={initialStock} onChange={(e) => setInitialStock(Number(e.target.value))} placeholder="Initial Stock" />
        <button type="submit">Create Product on Shards</button>
      </form>

      <div>
        <h3>Vendor Products (Click to Test Optimistic Lock Version Increment)</h3>
        <ul>
          {products.map((p) => (
            <li key={p.id} style={{ marginBottom: 8 }}>
              <strong>{p.name}</strong> ({p.sku}) — ${(p.price_cents / 100).toFixed(2)} | Version: <code>v{p.version}</code>{' '}
              <button onClick={() => handleOptimisticPriceBump(p)}>+$5.00 (expected_version={p.version})</button>
            </li>
          ))}
        </ul>
      </div>

      <div>
        <h3>Shard Inventory & Active Reservations</h3>
        <ul>
          {inventory.map((inv) => (
            <li key={inv.product_id}>
              {inv.name} ({inv.sku}): Available Stock = <strong>{inv.stock}</strong> | Reserved = <strong>{inv.reserved}</strong> (Row Version v{inv.version})
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
};
