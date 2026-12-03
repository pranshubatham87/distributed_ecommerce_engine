import React from 'react';
import { CartItem } from '../../types';

export const CartDrawer: React.FC<{ items: CartItem[]; subtotalCents: number; onCheckout: () => void }> = ({
  items,
  subtotalCents,
  onCheckout,
}) => {
  return (
    <aside style={{ border: '1px solid #cbd5e1', borderRadius: 8, padding: 16 }}>
      <h3>Shard-Local Shopping Cart</h3>
      {items.length === 0 ? (
        <p>Your cart is empty.</p>
      ) : (
        <>
          <ul>
            {items.map((item) => (
              <li key={item.id}>
                {item.product_name} × {item.quantity} — ${(item.line_total_cents / 100).toFixed(2)}
              </li>
            ))}
          </ul>
          <p><strong>Subtotal:</strong> ${(subtotalCents / 100).toFixed(2)}</p>
          <button onClick={onCheckout}>Idempotent Atomic Checkout</button>
        </>
      )}
    </aside>
  );
};
