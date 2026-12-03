import React from 'react';
import { Product } from '../../types';

export const CatalogGrid: React.FC<{ products: Product[]; onAddToCart: (productId: number) => void }> = ({ products, onAddToCart }) => {
  return (
    <section>
      <h2>Product Catalog (Read-Replica & Redis Cache-Aside)</h2>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 16 }}>
        {products.map((p) => (
          <div key={p.id} style={{ border: '1px solid #cbd5e1', borderRadius: 8, padding: 16 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <strong>{p.name}</strong>
              <small style={{ color: '#64748b' }}>v{p.version}</small>
            </div>
            <p style={{ fontSize: '0.9rem', color: '#475569' }}>{p.description}</p>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 12 }}>
              <span>${(p.price_cents / 100).toFixed(2)}</span>
              <button onClick={() => onAddToCart(p.id)}>Add to Cart</button>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
};
