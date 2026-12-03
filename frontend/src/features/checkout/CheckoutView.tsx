import React, { useState } from 'react';

export const CheckoutView: React.FC<{ onConfirmCheckout: (idempotencyKey: string, address: string) => void }> = ({
  onConfirmCheckout,
}) => {
  const [address, setAddress] = useState('221B Dashashwamedh Ghat Road, Varanasi');
  const [idemKey, setIdemKey] = useState(() => `idem_${Date.now()}`);

  return (
    <div style={{ padding: 16, border: '1px solid #94a3b8', borderRadius: 8 }}>
      <h3>Confirm Atomic Checkout</h3>
      <label>
        Shipping Address:
        <input value={address} onChange={(e) => setAddress(e.target.value)} style={{ width: '100%', marginTop: 4 }} />
      </label>
      <div style={{ marginTop: 8 }}>
        <small>Idempotency Key: <code>{idemKey}</code></small>
      </div>
      <button style={{ marginTop: 12 }} onClick={() => onConfirmCheckout(idemKey, address)}>
        Place Order (Reserve Inventory)
      </button>
    </div>
  );
};
