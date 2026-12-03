import React, { useEffect, useState } from 'react';
import { apiRequest } from '../api/client';
import { Navbar } from '../components/Navbar';
import { AuthPanel } from '../features/auth/AuthPanel';
import { CatalogGrid } from '../features/catalog/CatalogGrid';
import { CartDrawer } from '../features/cart/CartDrawer';
import { CheckoutView } from '../features/checkout/CheckoutView';
import { OrderHistory } from '../features/orders/OrderHistory';
import { VendorDashboard } from '../features/vendor/VendorDashboard';
import { AdminTelemetryDashboard } from '../features/admin/AdminTelemetryDashboard';
import { CartItem, Order, Product, UserRole } from '../types';

export const App: React.FC = () => {
  const [role, setRole] = useState<UserRole>('customer');
  const [shardId, setShardId] = useState<string>('shard_A');
  const [token, setToken] = useState<string>('');
  const [products, setProducts] = useState<Product[]>([]);
  const [cartItems, setCartItems] = useState<CartItem[]>([]);
  const [subtotalCents, setSubtotalCents] = useState<number>(0);
  const [orders, setOrders] = useState<Order[]>([]);
  const [showCheckout, setShowCheckout] = useState<boolean>(false);
  const [searchQuery, setSearchQuery] = useState<string>('');

  const loadCatalog = async (q = '') => {
    try {
      const path = q ? `/search?q=${encodeURIComponent(q)}` : '/products?limit=20';
      const data = await apiRequest<{ items: Product[] }>(path);
      setProducts(data.items);
    } catch {
      // ignore when backend is offline in static preview
    }
  };

  const loadCustomerState = async (jwt: string) => {
    if (!jwt) return;
    try {
      const [cartData, orderData] = await Promise.all([
        apiRequest<{ items: CartItem[]; subtotal_cents: number; shard_id: string }>('/cart', {}, jwt),
        apiRequest<{ items: Order[]; shard_id: string }>('/orders', {}, jwt),
      ]);
      setCartItems(cartData.items);
      setSubtotalCents(cartData.subtotal_cents);
      setOrders(orderData.items);
      setShardId(cartData.shard_id);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    loadCatalog();
  }, []);

  const handleAddToCart = async (productId: number) => {
    if (!token) return;
    await apiRequest('/cart/items', { method: 'POST', body: JSON.stringify({ product_id: productId, quantity: 1 }) }, token);
    loadCustomerState(token);
  };

  const handleConfirmCheckout = async (idempotencyKey: string, shippingAddress: string) => {
    if (!token) return;
    await apiRequest(
      '/checkout',
      { method: 'POST', body: JSON.stringify({ idempotency_key: idempotencyKey, shipping_address: shippingAddress }) },
      token
    );
    setShowCheckout(false);
    loadCustomerState(token);
    loadCatalog(searchQuery);
  };

  return (
    <div style={{ fontFamily: 'system-ui, sans-serif', minHeight: '100vh', background: '#f8fafc', color: '#0f172a' }}>
      <Navbar activeRole={role} onSelectRole={setRole} routedShard={shardId} />
      <main style={{ maxWidth: 1200, margin: '0 auto', padding: 24, display: 'grid', gap: 20 }}>
        <AuthPanel
          onAuthenticated={(tok, shard) => {
            setToken(tok);
            setShardId(shard);
            loadCustomerState(tok);
          }}
        />
        {role === 'customer' && (
          <>
            <div style={{ display: 'flex', gap: 8 }}>
              <input
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search catalog via read replicas..."
                style={{ flex: 1, padding: 8 }}
              />
              <button onClick={() => loadCatalog(searchQuery)}>Search</button>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr', gap: 20 }}>
              <CatalogGrid products={products} onAddToCart={handleAddToCart} />
              <div style={{ display: 'grid', gap: 16, alignContent: 'start' }}>
                <CartDrawer items={cartItems} subtotalCents={subtotalCents} onCheckout={() => setShowCheckout(true)} />
                {showCheckout && <CheckoutView onConfirmCheckout={handleConfirmCheckout} />}
              </div>
            </div>
            <OrderHistory orders={orders} />
          </>
        )}
        {role === 'vendor' && <VendorDashboard token={token} />}
        {role === 'admin' && <AdminTelemetryDashboard token={token} />}
      </main>
    </div>
  );
};
