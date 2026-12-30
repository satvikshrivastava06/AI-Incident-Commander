import { useState, useEffect, useRef } from 'react'

const GATEWAY_URL = import.meta.env.VITE_GATEWAY_URL || 'http://localhost:8005'

// ─────────────────────────────────────────────────────────────────
// Product catalog  —  real Unsplash photos, real-world pricing
// ─────────────────────────────────────────────────────────────────
const PRODUCTS = [
  {
    item_id: 'item_001',
    name: 'Logitech MX Master 3S',
    brand: 'Logitech',
    price: 2499,
    originalPrice: 3499,
    image: 'https://images.unsplash.com/photo-1527864550417-7fd91fc51a46?w=400&q=80',
    category: 'Mice',
    badge: 'Best Seller',
    badgeColor: '#ff9900',
    description: 'Advanced wireless mouse with ultra-fast 8K DPI sensor, silent clicks, and 70-day battery life.',
    rating: 4.6,
    reviews: 4821,
    inStock: true,
    deliveryDays: 2,
  },
  {
    item_id: 'item_002',
    name: 'Keychron K2 Mechanical Keyboard',
    brand: 'Keychron',
    price: 6499,
    originalPrice: 7999,
    image: 'https://images.unsplash.com/photo-1587829741301-dc798b83add3?w=400&q=80',
    category: 'Keyboards',
    badge: '19% off',
    badgeColor: '#cc0c39',
    description: 'Compact 75% wireless mechanical keyboard with RGB backlight, Gateron switches, and Mac/Windows layout.',
    rating: 4.7,
    reviews: 2340,
    inStock: true,
    deliveryDays: 1,
  },
  {
    item_id: 'item_003',
    name: 'Anker 7-in-1 USB-C Hub',
    brand: 'Anker',
    price: 3299,
    originalPrice: 4499,
    image: 'https://images.unsplash.com/photo-1625895197185-efcec01cffe0?w=400&q=80',
    category: 'Accessories',
    badge: 'Deal of the Day',
    badgeColor: '#cc0c39',
    description: '4K HDMI, 3× USB-A 3.0, SD + microSD card reader, 100W Power Delivery pass-through.',
    rating: 4.4,
    reviews: 1890,
    inStock: true,
    deliveryDays: 2,
  },
  {
    item_id: 'item_004',
    name: 'Rain Design mStand',
    brand: 'Rain Design',
    price: 4599,
    originalPrice: 5499,
    image: 'https://images.unsplash.com/photo-1593642632559-0c6d3fc62b89?w=400&q=80',
    category: 'Accessories',
    badge: null,
    badgeColor: null,
    description: 'Single-piece brushed aluminum laptop stand. Ergonomic 30° angle, adjustable height, cable management slot.',
    rating: 4.8,
    reviews: 3012,
    inStock: true,
    deliveryDays: 3,
  },
  {
    item_id: 'item_005',
    name: 'Logitech C920 HD Webcam',
    brand: 'Logitech',
    price: 5799,
    originalPrice: 7499,
    image: 'https://images.unsplash.com/photo-1624969862293-b749659ccc4e?w=400&q=80',
    category: 'Webcams',
    badge: 'Limited Stock',
    badgeColor: '#067d62',
    description: 'Full HD 1080p/30fps webcam with autofocus, dual stereo mics, and universal clip for monitors and laptops.',
    rating: 4.5,
    reviews: 9120,
    inStock: true,
    deliveryDays: 2,
  },
  {
    item_id: 'item_006',
    name: 'Samsung 27" Curved Monitor',
    brand: 'Samsung',
    price: 18999,
    originalPrice: 24999,
    image: 'https://images.unsplash.com/photo-1555041469-a586c61ea9bc?w=400&q=80',
    category: 'Monitors',
    badge: '24% off',
    badgeColor: '#cc0c39',
    description: '27-inch FHD curved gaming monitor, 165Hz refresh rate, 1ms response time, AMD FreeSync Premium.',
    rating: 4.5,
    reviews: 6534,
    inStock: true,
    deliveryDays: 4,
  },
  {
    item_id: 'item_007',
    name: 'Sony WH-1000XM5 Headphones',
    brand: 'Sony',
    price: 24990,
    originalPrice: 34990,
    image: 'https://images.unsplash.com/photo-1505740420928-5e560c06d30e?w=400&q=80',
    category: 'Audio',
    badge: 'Top Rated',
    badgeColor: '#ff9900',
    description: 'Industry-leading noise cancellation, 30-hour battery, multipoint connection for 2 devices simultaneously.',
    rating: 4.9,
    reviews: 15200,
    inStock: true,
    deliveryDays: 1,
  },
  {
    item_id: 'item_008',
    name: 'SteelSeries Arctis Nova Pro',
    brand: 'SteelSeries',
    price: 15999,
    originalPrice: 19999,
    image: 'https://images.unsplash.com/photo-1612198188060-c7c2a3b66eae?w=400&q=80',
    category: 'Audio',
    badge: 'New Launch',
    badgeColor: '#067d62',
    description: 'Premium wired gaming headset with active noise cancellation, hi-res audio, and hot-swap battery system.',
    rating: 4.6,
    reviews: 3401,
    inStock: false,
    deliveryDays: 7,
  },
]

const CATEGORIES = ['All', 'Mice', 'Keyboards', 'Accessories', 'Monitors', 'Webcams', 'Audio']

const NAV_LINKS = ['Today\'s Deals', 'Electronics', 'Computers', 'Mobiles', 'Fashion', 'Home', 'Books']

// ─────────────────────────────────────────────────────────────────
// Helpers
// ─────────────────────────────────────────────────────────────────
function formatINR(n) {
  return '₹' + n.toLocaleString('en-IN')
}

function discount(orig, curr) {
  return Math.round(((orig - curr) / orig) * 100)
}

function Stars({ rating, size = 14 }) {
  const full = Math.floor(rating)
  const frac = rating % 1
  const stars = []
  for (let i = 0; i < 5; i++) {
    if (i < full) stars.push('full')
    else if (i === full && frac >= 0.5) stars.push('half')
    else stars.push('empty')
  }
  return (
    <span style={{ display: 'inline-flex', gap: 1 }}>
      {stars.map((s, i) => (
        <svg key={i} width={size} height={size} viewBox="0 0 24 24" fill={s === 'empty' ? 'none' : '#f59e0b'} stroke="#f59e0b" strokeWidth="1.5">
          {s === 'half' ? (
            <>
              <defs><clipPath id={`half-${i}`}><rect x="0" y="0" width="12" height="24" /></clipPath></defs>
              <polygon points="12,2 15.09,8.26 22,9.27 17,14.14 18.18,21.02 12,17.77 5.82,21.02 7,14.14 2,9.27 8.91,8.26" fill="#f59e0b" clipPath={`url(#half-${i})`} />
              <polygon points="12,2 15.09,8.26 22,9.27 17,14.14 18.18,21.02 12,17.77 5.82,21.02 7,14.14 2,9.27 8.91,8.26" fill="none" />
            </>
          ) : (
            <polygon points="12,2 15.09,8.26 22,9.27 17,14.14 18.18,21.02 12,17.77 5.82,21.02 7,14.14 2,9.27 8.91,8.26" />
          )}
        </svg>
      ))}
    </span>
  )
}

function RatingBadge({ rating }) {
  const bg = rating >= 4.5 ? '#388e3c' : rating >= 4 ? '#689f38' : '#fbc02d'
  return (
    <span style={{
      background: bg, color: '#fff', fontSize: 12, fontWeight: 700,
      padding: '2px 6px', borderRadius: 4, display: 'inline-flex', alignItems: 'center', gap: 3,
    }}>
      {rating} ★
    </span>
  )
}

function Toast({ message, onClose }) {
  useEffect(() => { const t = setTimeout(onClose, 2800); return () => clearTimeout(t) }, [onClose])
  return (
    <div style={S.toast}>
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2.5"><polyline points="20 6 9 17 4 12" /></svg>
      {message}
    </div>
  )
}

// ─────────────────────────────────────────────────────────────────
// Navbar
// ─────────────────────────────────────────────────────────────────
function Navbar({ cartCount, onCartOpen, onSearchChange, searchQuery }) {
  return (
    <header>
      {/* Top bar */}
      <div style={S.navTop}>
        <div style={S.navInner}>
          {/* Logo */}
          <a href="#" style={S.logo}>
            <svg width="28" height="28" viewBox="0 0 48 48" fill="none">
              <rect width="48" height="48" rx="8" fill="#ff9900"/>
              <text x="24" y="34" textAnchor="middle" fontSize="26" fontWeight="900" fill="#131921">Z</text>
            </svg>
            <span style={{ fontSize: 22, fontWeight: 800, color: '#fff', letterSpacing: -0.5 }}>
              Zmart
            </span>
          </a>

          {/* Search bar */}
          <div style={S.searchWrap}>
            <select style={S.searchCat}>
              <option>All</option>
              {CATEGORIES.slice(1).map(c => <option key={c}>{c}</option>)}
            </select>
            <input
              style={S.searchInput}
              placeholder="Search products, brands and more…"
              value={searchQuery}
              onChange={e => onSearchChange(e.target.value)}
            />
            <button style={S.searchBtn}>
              <svg width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2.5" viewBox="0 0 24 24">
                <circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>
              </svg>
            </button>
          </div>

          {/* Right actions */}
          <div style={{ display: 'flex', alignItems: 'center', gap: 24 }}>
            <div style={S.navAction}>
              <span style={S.navActionSmall}>Hello, Sign in</span>
              <span style={S.navActionBig}>Account &amp; Lists ▾</span>
            </div>
            <div style={S.navAction}>
              <span style={S.navActionSmall}>Returns</span>
              <span style={S.navActionBig}>&amp; Orders</span>
            </div>
            <button style={S.cartIconBtn} onClick={onCartOpen}>
              <span style={S.cartIconWrap}>
                <svg width="28" height="28" fill="none" stroke="#fff" strokeWidth="2" viewBox="0 0 24 24">
                  <circle cx="9" cy="21" r="1"/><circle cx="20" cy="21" r="1"/>
                  <path d="M1 1h4l2.68 13.39a2 2 0 0 0 2 1.61h9.72a2 2 0 0 0 2-1.61L23 6H6"/>
                </svg>
                {cartCount > 0 && <span style={S.cartBadge}>{cartCount}</span>}
              </span>
              <span style={{ color: '#fff', fontWeight: 700, fontSize: 14 }}>Cart</span>
            </button>
          </div>
        </div>
      </div>

      {/* Nav links */}
      <div style={S.navLinks}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 4, maxWidth: 1280, margin: '0 auto', padding: '0 16px' }}>
          <button style={{ ...S.navLink, fontWeight: 700 }}>
            <svg width="16" height="16" fill="currentColor" viewBox="0 0 24 24" style={{ marginRight: 4 }}>
              <path d="M4 6h16M4 12h16M4 18h16" stroke="currentColor" strokeWidth="2" fill="none"/>
            </svg>
            All
          </button>
          {NAV_LINKS.map(l => <button key={l} style={S.navLink}>{l}</button>)}
        </div>
      </div>
    </header>
  )
}

// ─────────────────────────────────────────────────────────────────
// Hero banner
// ─────────────────────────────────────────────────────────────────
function HeroBanner() {
  const slides = [
    {
      bg: 'linear-gradient(120deg,#1a1a2e 0%,#16213e 60%,#0f3460 100%)',
      tag: 'Up to 50% off',
      title: 'Electronics Sale',
      subtitle: 'Premium peripherals, monitors & audio gear at unbeatable prices',
      cta: 'Shop Now',
      img: 'https://images.unsplash.com/photo-1593640495253-23196b27a87f?w=600&q=80',
    },
    {
      bg: 'linear-gradient(120deg,#1b4332 0%,#2d6a4f 60%,#52b788 100%)',
      tag: 'New Arrivals',
      title: 'Mechanical Keyboards',
      subtitle: 'Tactile, clicky, smooth — find your perfect switch type today',
      cta: 'Explore',
      img: 'https://images.unsplash.com/photo-1587829741301-dc798b83add3?w=600&q=80',
    },
    {
      bg: 'linear-gradient(120deg,#3d0000 0%,#7b1d1d 60%,#b91c1c 100%)',
      tag: 'Deal of the Day',
      title: 'Sony WH-1000XM5',
      subtitle: 'Industry-leading noise cancellation. Up to ₹10,000 off',
      cta: 'Grab the Deal',
      img: 'https://images.unsplash.com/photo-1505740420928-5e560c06d30e?w=600&q=80',
    },
  ]

  const [idx, setIdx] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setIdx(i => (i + 1) % slides.length), 4500)
    return () => clearInterval(t)
  }, [])

  const s = slides[idx]
  return (
    <div style={{ ...S.heroBanner, background: s.bg }}>
      <div style={S.heroContent}>
        <span style={S.heroTag}>{s.tag}</span>
        <h1 style={S.heroTitle}>{s.title}</h1>
        <p style={S.heroSub}>{s.subtitle}</p>
        <button style={S.heroCta}>{s.cta} →</button>
      </div>
      <div style={S.heroImgWrap}>
        <img src={s.img} alt="" style={S.heroImg} key={idx} />
      </div>
      {/* Dots */}
      <div style={S.heroDots}>
        {slides.map((_, i) => (
          <button key={i} onClick={() => setIdx(i)}
            style={{ ...S.heroDot, opacity: i === idx ? 1 : 0.4 }} />
        ))}
      </div>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────────
// Category bar
// ─────────────────────────────────────────────────────────────────
const CAT_ICONS = {
  All: '🛍️', Mice: '🖱️', Keyboards: '⌨️', Accessories: '🔌',
  Monitors: '🖥️', Webcams: '📷', Audio: '🎧',
}

function CategoryBar({ active, onChange }) {
  return (
    <div style={S.catBar}>
      <div style={S.catInner}>
        {CATEGORIES.map(c => (
          <button key={c} style={{ ...S.catBtn, ...(active === c ? S.catBtnActive : {}) }}
            onClick={() => onChange(c)}>
            <span style={{ fontSize: 22 }}>{CAT_ICONS[c]}</span>
            <span style={{ fontSize: 12, fontWeight: 600 }}>{c}</span>
          </button>
        ))}
      </div>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────────
// Deal strip
// ─────────────────────────────────────────────────────────────────
function DealStrip() {
  const deals = [
    { icon: '🚚', title: 'Free Delivery', sub: 'On orders above ₹499' },
    { icon: '↩️', title: '10-Day Returns', sub: 'Hassle-free returns' },
    { icon: '🔒', title: 'Secure Payment', sub: '100% safe checkout' },
    { icon: '⚡', title: 'Same Day', sub: 'Available in select cities' },
  ]
  return (
    <div style={S.dealStrip}>
      {deals.map((d, i) => (
        <div key={i} style={S.dealItem}>
          <span style={{ fontSize: 24 }}>{d.icon}</span>
          <div>
            <div style={{ fontWeight: 700, fontSize: 13 }}>{d.title}</div>
            <div style={{ fontSize: 12, color: '#6b7280' }}>{d.sub}</div>
          </div>
        </div>
      ))}
    </div>
  )
}

// ─────────────────────────────────────────────────────────────────
// Product card
// ─────────────────────────────────────────────────────────────────
function ProductCard({ product, onAddToCart, onWishlist, isWishlisted }) {
  const [imgErr, setImgErr] = useState(false)
  const disc = discount(product.originalPrice, product.price)

  return (
    <div style={S.card} onMouseEnter={e => e.currentTarget.style.boxShadow = '0 8px 32px rgba(0,0,0,.14)'}
      onMouseLeave={e => e.currentTarget.style.boxShadow = S.card.boxShadow}>

      {/* Image */}
      <div style={S.cardImg}>
        {product.badge && (
          <span style={{ ...S.badge, background: product.badgeColor }}>{product.badge}</span>
        )}
        <button style={S.wishBtn} onClick={() => onWishlist(product.item_id)}
          title={isWishlisted ? 'Remove from wishlist' : 'Add to wishlist'}>
          <svg width="18" height="18" viewBox="0 0 24 24"
            fill={isWishlisted ? '#ef4444' : 'none'}
            stroke={isWishlisted ? '#ef4444' : '#9ca3af'} strokeWidth="2">
            <path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/>
          </svg>
        </button>
        {imgErr ? (
          <div style={{ fontSize: 64, display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%' }}>
            🛍️
          </div>
        ) : (
          <img src={product.image} alt={product.name} style={S.cardImgEl}
            onError={() => setImgErr(true)} />
        )}
      </div>

      {/* Info */}
      <div style={S.cardBody}>
        <div style={S.cardBrand}>{product.brand}</div>
        <h3 style={S.cardName}>{product.name}</h3>
        <p style={S.cardDesc}>{product.description}</p>

        {/* Rating */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, margin: '8px 0' }}>
          <RatingBadge rating={product.rating} />
          <span style={{ fontSize: 12, color: '#6b7280' }}>
            ({product.reviews.toLocaleString()} ratings)
          </span>
        </div>

        {/* Price */}
        <div style={S.priceRow}>
          <span style={S.price}>{formatINR(product.price)}</span>
          <span style={S.origPrice}>{formatINR(product.originalPrice)}</span>
          <span style={S.discBadge}>{disc}% off</span>
        </div>

        {/* Delivery */}
        <div style={S.delivery}>
          {product.inStock ? (
            <>
              <span style={{ color: '#388e3c', fontWeight: 600, fontSize: 12 }}>✓ In Stock</span>
              <span style={{ color: '#6b7280', fontSize: 12 }}> · FREE delivery in {product.deliveryDays} day{product.deliveryDays > 1 ? 's' : ''}</span>
            </>
          ) : (
            <span style={{ color: '#ef4444', fontSize: 12 }}>Currently Unavailable</span>
          )}
        </div>

        <button
          style={{ ...S.addBtn, ...(product.inStock ? {} : S.addBtnDisabled) }}
          onClick={() => product.inStock && onAddToCart(product)}
          disabled={!product.inStock}
        >
          {product.inStock ? 'Add to Cart' : 'Notify Me'}
        </button>
      </div>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────────
// Cart sidebar
// ─────────────────────────────────────────────────────────────────
function CartSidebar({ cart, onUpdateQty, onRemove, onCheckout, isOpen, onClose }) {
  const total = cart.reduce((s, i) => s + i.price * i.qty, 0)
  const savings = cart.reduce((s, i) => s + (i.originalPrice - i.price) * i.qty, 0)

  return (
    <>
      {isOpen && <div style={S.overlay} onClick={onClose} />}
      <aside style={{ ...S.cart, right: isOpen ? 0 : -480 }}>
        <div style={S.cartHead}>
          <div>
            <div style={{ fontWeight: 700, fontSize: 18 }}>Shopping Cart</div>
            <div style={{ fontSize: 12, color: '#388e3c', fontWeight: 600 }}>
              {savings > 0 ? `You save ${formatINR(savings)}` : ''}
            </div>
          </div>
          <button style={S.closeBtn} onClick={onClose}>✕</button>
        </div>

        {cart.length === 0 ? (
          <div style={S.cartEmpty}>
            <svg width="80" height="80" fill="none" stroke="#d1d5db" strokeWidth="1.5" viewBox="0 0 24 24">
              <circle cx="9" cy="21" r="1"/><circle cx="20" cy="21" r="1"/>
              <path d="M1 1h4l2.68 13.39a2 2 0 0 0 2 1.61h9.72a2 2 0 0 0 2-1.61L23 6H6"/>
            </svg>
            <p style={{ marginTop: 16, fontWeight: 600, color: '#374151' }}>Your cart is empty</p>
            <p style={{ fontSize: 13, color: '#9ca3af' }}>Add items to get started</p>
          </div>
        ) : (
          <>
            <ul style={S.cartList}>
              {cart.map(item => (
                <li key={item.item_id} style={S.cartItem}>
                  <img src={item.image} alt={item.name} style={S.cartItemImg}
                    onError={e => { e.target.style.display = 'none' }} />
                  <div style={{ flex: 1 }}>
                    <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 2 }}>{item.name}</div>
                    <div style={{ fontSize: 13, color: '#6b7280', marginBottom: 6 }}>{item.brand}</div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <div style={S.qtyWrap}>
                        <button style={S.qtyBtn} onClick={() => onUpdateQty(item.item_id, item.qty - 1)}>−</button>
                        <span style={{ minWidth: 20, textAlign: 'center', fontWeight: 600, fontSize: 14 }}>{item.qty}</span>
                        <button style={S.qtyBtn} onClick={() => onUpdateQty(item.item_id, item.qty + 1)}>+</button>
                      </div>
                      <button style={S.removeBtn} onClick={() => onRemove(item.item_id)}>Delete</button>
                    </div>
                  </div>
                  <div style={{ textAlign: 'right' }}>
                    <div style={{ fontWeight: 700, fontSize: 15 }}>{formatINR(item.price * item.qty)}</div>
                    <div style={{ fontSize: 12, color: '#9ca3af', textDecoration: 'line-through' }}>
                      {formatINR(item.originalPrice * item.qty)}
                    </div>
                  </div>
                </li>
              ))}
            </ul>

            <div style={S.cartFoot}>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                <span style={{ fontSize: 13, color: '#6b7280' }}>Subtotal ({cart.reduce((s,i)=>s+i.qty,0)} items)</span>
                <span style={{ fontWeight: 600 }}>{formatINR(total)}</span>
              </div>
              {savings > 0 && (
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                  <span style={{ fontSize: 13, color: '#388e3c' }}>Discount</span>
                  <span style={{ fontWeight: 600, color: '#388e3c' }}>−{formatINR(savings)}</span>
                </div>
              )}
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 20, paddingTop: 12, borderTop: '1px solid #e5e7eb' }}>
                <span style={{ fontWeight: 700, fontSize: 16 }}>Total</span>
                <span style={{ fontWeight: 800, fontSize: 20, color: '#1a1a2e' }}>{formatINR(total)}</span>
              </div>
              <button style={S.checkoutBtn} onClick={onCheckout}>
                Proceed to Checkout →
              </button>
              <p style={{ fontSize: 11, color: '#9ca3af', textAlign: 'center', marginTop: 10 }}>
                🔒 Secure checkout · EMI available
              </p>
            </div>
          </>
        )}
      </aside>
    </>
  )
}

// ─────────────────────────────────────────────────────────────────
// Checkout modal
// ─────────────────────────────────────────────────────────────────
function CheckoutModal({ cart, onClose, onSuccess }) {
  const [step, setStep] = useState(1) // 1=address, 2=payment, 3=success
  const [username, setUsername] = useState('demo_user')
  const [password, setPassword] = useState('demo_pass')
  const [processing, setProcessing] = useState(false)
  const [error, setError] = useState(null)
  const [result, setResult] = useState(null)
  const [payMethod, setPayMethod] = useState('upi')

  const total = cart.reduce((s, i) => s + i.price * i.qty, 0)
  const savings = cart.reduce((s, i) => s + (i.originalPrice - i.price) * i.qty, 0)

  const handlePay = async () => {
    setProcessing(true)
    setError(null)
    try {
      const res = await fetch(`${GATEWAY_URL}/checkout`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password, item_id: cart[0].item_id, amount: total }),
      })
      if (!res.ok) {
        const e = await res.json()
        throw new Error(e.detail || `Error ${res.status}`)
      }
      const data = await res.json()
      setResult(data)
      setStep(3)
      setTimeout(() => onSuccess(data), 3500)
    } catch (e) {
      setError(e.message)
    } finally {
      setProcessing(false)
    }
  }

  return (
    <div style={S.overlay} onClick={onClose}>
      <div style={S.modal} onClick={e => e.stopPropagation()}>
        {/* Progress bar */}
        {step < 3 && (
          <div style={S.steps}>
            {['Cart', 'Address', 'Payment'].map((s, i) => (
              <div key={s} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <div style={{
                  ...S.stepDot,
                  background: i + 1 <= step ? '#ff9900' : '#e5e7eb',
                  color: i + 1 <= step ? '#fff' : '#9ca3af',
                }}>{i + 1}</div>
                <span style={{ fontSize: 13, fontWeight: i + 1 === step ? 700 : 400, color: i + 1 <= step ? '#1a1a2e' : '#9ca3af' }}>{s}</span>
                {i < 2 && <div style={{ width: 32, height: 1, background: '#e5e7eb' }} />}
              </div>
            ))}
          </div>
        )}

        <button style={{ ...S.closeBtn, position: 'absolute', top: 16, right: 16 }} onClick={onClose}>✕</button>

        {step === 3 ? (
          <div style={{ textAlign: 'center', padding: '32px 0' }}>
            <div style={{ width: 72, height: 72, borderRadius: '50%', background: '#388e3c', display: 'flex', alignItems: 'center', justifyContent: 'center', margin: '0 auto 20px', fontSize: 36 }}>
              ✓
            </div>
            <h2 style={{ fontSize: 24, fontWeight: 800, marginBottom: 8, color: '#388e3c' }}>Order Placed! 🎉</h2>
            <p style={{ fontSize: 14, color: '#6b7280', marginBottom: 16 }}>
              Your order has been confirmed. You'll receive an email shortly.
            </p>
            <div style={{ background: '#f9fafb', borderRadius: 8, padding: 16, marginBottom: 20, fontSize: 13 }}>
              <div style={{ marginBottom: 6 }}><strong>Order ID:</strong> <code style={{ background: '#e5e7eb', padding: '2px 6px', borderRadius: 4 }}>{result?.transaction_id?.slice(0, 16)}…</code></div>
              <div><strong>Amount Paid:</strong> {formatINR(total)}</div>
            </div>
            {result?.recommendations?.length > 0 && (
              <div style={{ textAlign: 'left' }}>
                <h4 style={{ fontSize: 14, fontWeight: 700, marginBottom: 10, color: '#374151' }}>You might also like</h4>
                {result.recommendations.map((r, i) => (
                  <div key={i} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, padding: '6px 0', borderBottom: '1px solid #f3f4f6' }}>
                    <span>{r.item_name}</span>
                    <span style={{ color: '#ff9900', fontWeight: 600 }}>Score: {r.score}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        ) : step === 1 ? (
          <>
            <h2 style={{ fontSize: 18, fontWeight: 700, marginBottom: 20 }}>Delivery Address</h2>
            <div style={S.formGrid}>
              <input style={S.input} placeholder="Full Name" defaultValue="Satvik Shrivastava" />
              <input style={S.input} placeholder="Mobile Number" defaultValue="+91 98765 43210" />
              <input style={{ ...S.input, gridColumn: 'span 2' }} placeholder="Pincode" defaultValue="400001" />
              <input style={{ ...S.input, gridColumn: 'span 2' }} placeholder="Address Line 1" defaultValue="Flat 4B, Sunrise Towers" />
              <input style={S.input} placeholder="City" defaultValue="Mumbai" />
              <input style={S.input} placeholder="State" defaultValue="Maharashtra" />
            </div>
            <button style={S.checkoutBtn} onClick={() => setStep(2)}>
              Deliver to this Address →
            </button>
          </>
        ) : (
          <>
            <h2 style={{ fontSize: 18, fontWeight: 700, marginBottom: 16 }}>Payment</h2>

            {/* Order summary */}
            <div style={{ background: '#f9fafb', borderRadius: 8, padding: 16, marginBottom: 20, fontSize: 14 }}>
              {cart.map(item => (
                <div key={item.item_id} style={{ display: 'flex', justifyContent: 'space-between', padding: '4px 0' }}>
                  <span style={{ color: '#374151' }}>{item.name} ×{item.qty}</span>
                  <span style={{ fontWeight: 600 }}>{formatINR(item.price * item.qty)}</span>
                </div>
              ))}
              <div style={{ borderTop: '1px solid #e5e7eb', marginTop: 10, paddingTop: 10, display: 'flex', justifyContent: 'space-between', fontWeight: 700, fontSize: 15 }}>
                <span>Total</span>
                <span>{formatINR(total)}</span>
              </div>
              {savings > 0 && <div style={{ color: '#388e3c', fontSize: 12, marginTop: 4 }}>You save {formatINR(savings)} on this order</div>}
            </div>

            {/* Payment method */}
            <div style={{ marginBottom: 20 }}>
              <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 10, color: '#374151' }}>Choose Payment Method</div>
              {[
                { id: 'upi', label: 'UPI', sub: 'Google Pay, PhonePe, BHIM', icon: '📱' },
                { id: 'card', label: 'Credit / Debit Card', sub: 'Visa, Mastercard, RuPay', icon: '💳' },
                { id: 'cod', label: 'Cash on Delivery', sub: 'Pay when delivered', icon: '💵' },
              ].map(m => (
                <label key={m.id} style={{ ...S.payMethod, borderColor: payMethod === m.id ? '#ff9900' : '#e5e7eb', background: payMethod === m.id ? '#fff9f0' : '#fff' }}>
                  <input type="radio" name="pay" value={m.id} checked={payMethod === m.id} onChange={() => setPayMethod(m.id)} style={{ marginRight: 10 }} />
                  <span style={{ fontSize: 20, marginRight: 10 }}>{m.icon}</span>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 14 }}>{m.label}</div>
                    <div style={{ fontSize: 12, color: '#6b7280' }}>{m.sub}</div>
                  </div>
                </label>
              ))}
            </div>

            {/* Hidden credentials for backend auth */}
            <input type="hidden" value={username} />
            <input type="hidden" value={password} />

            {error && (
              <div style={S.errBox}>
                <strong>Payment failed:</strong> {error}
                <div style={{ fontSize: 12, marginTop: 4 }}>Make sure the backend services are running.</div>
              </div>
            )}

            <button style={{ ...S.checkoutBtn, opacity: processing ? 0.7 : 1 }}
              onClick={handlePay} disabled={processing}>
              {processing ? '⏳ Processing…' : `Pay ${formatINR(total)} →`}
            </button>
            <p style={{ fontSize: 11, color: '#9ca3af', textAlign: 'center', marginTop: 10 }}>
              🔒 256-bit SSL encrypted · Zmart is PCI-DSS compliant
            </p>
          </>
        )}
      </div>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────────
// Footer
// ─────────────────────────────────────────────────────────────────
function Footer() {
  const cols = [
    { title: 'Get to Know Us', links: ['About Zmart', 'Careers', 'Press Releases', 'Investor Relations'] },
    { title: 'Connect with Us', links: ['Facebook', 'Twitter', 'Instagram', 'YouTube'] },
    { title: 'Make Money with Us', links: ['Sell on Zmart', 'Affiliate Programme', 'Advertise', 'Sell Apps'] },
    { title: 'Let Us Help You', links: ['Your Account', 'Returns Centre', 'Recalls & Product Safety', 'Help'] },
  ]
  return (
    <footer>
      <div style={S.footerBack} />
      <div style={S.footerMain}>
        <div style={S.footerGrid}>
          {cols.map(col => (
            <div key={col.title}>
              <h4 style={S.footerHead}>{col.title}</h4>
              {col.links.map(l => <a key={l} href="#" style={S.footerLink}>{l}</a>)}
            </div>
          ))}
        </div>
      </div>
      <div style={S.footerBottom}>
        <div style={{ fontSize: 20, fontWeight: 800, letterSpacing: -0.5, marginBottom: 4 }}>Zmart</div>
        <p style={{ fontSize: 12, color: '#9ca3af' }}>
          © 2024 Zmart.in · Conditions of Use · Privacy Notice · Your Ads Privacy Choices
        </p>
      </div>
    </footer>
  )
}

// ─────────────────────────────────────────────────────────────────
// App
// ─────────────────────────────────────────────────────────────────
export default function App() {
  const [cart, setCart] = useState([])
  const [wishlist, setWishlist] = useState(new Set())
  const [cartOpen, setCartOpen] = useState(false)
  const [checkoutOpen, setCheckoutOpen] = useState(false)
  const [toast, setToast] = useState(null)
  const [category, setCategory] = useState('All')
  const [search, setSearch] = useState('')
  const [sort, setSort] = useState('featured')

  const cartCount = cart.reduce((s, i) => s + i.qty, 0)

  const filtered = PRODUCTS
    .filter(p => category === 'All' || p.category === category)
    .filter(p => !search || p.name.toLowerCase().includes(search.toLowerCase()) || p.brand.toLowerCase().includes(search.toLowerCase()))
    .sort((a, b) => {
      if (sort === 'price_asc') return a.price - b.price
      if (sort === 'price_desc') return b.price - a.price
      if (sort === 'rating') return b.rating - a.rating
      return 0
    })

  const addToCart = p => {
    setCart(prev => {
      const ex = prev.find(i => i.item_id === p.item_id)
      if (ex) return prev.map(i => i.item_id === p.item_id ? { ...i, qty: i.qty + 1 } : i)
      return [...prev, { ...p, qty: 1 }]
    })
    setToast(`${p.name} added to cart`)
  }

  const updateQty = (id, qty) => {
    if (qty < 1) { setCart(prev => prev.filter(i => i.item_id !== id)); return }
    setCart(prev => prev.map(i => i.item_id === id ? { ...i, qty } : i))
  }

  const toggleWishlist = id => {
    setWishlist(prev => {
      const n = new Set(prev)
      if (n.has(id)) { n.delete(id); setToast('Removed from wishlist') }
      else { n.add(id); setToast('Added to wishlist ♥') }
      return n
    })
  }

  const handleSuccess = () => {
    setCheckoutOpen(false)
    setCartOpen(false)
    setCart([])
    setToast('Order placed successfully! 🎉')
  }

  return (
    <>
      <style>{css}</style>

      {toast && <Toast message={toast} onClose={() => setToast(null)} />}

      <Navbar cartCount={cartCount} onCartOpen={() => setCartOpen(true)}
        onSearchChange={setSearch} searchQuery={search} />

      <HeroBanner />
      <DealStrip />
      <CategoryBar active={category} onChange={setCategory} />

      <main style={{ maxWidth: 1280, margin: '0 auto', padding: '24px 16px 64px' }}>
        {/* Results bar */}
        <div style={S.resultsBar}>
          <span style={{ fontSize: 14, color: '#374151', fontWeight: 500 }}>
            {filtered.length} result{filtered.length !== 1 ? 's' : ''}{category !== 'All' ? ` in ${category}` : ''}
            {search ? ` for "${search}"` : ''}
          </span>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <label style={{ fontSize: 13, color: '#6b7280' }}>Sort by:</label>
            <select style={S.sortSelect} value={sort} onChange={e => setSort(e.target.value)}>
              <option value="featured">Featured</option>
              <option value="rating">Avg. Rating</option>
              <option value="price_asc">Price: Low to High</option>
              <option value="price_desc">Price: High to Low</option>
            </select>
          </div>
        </div>

        {filtered.length === 0 ? (
          <div style={{ textAlign: 'center', padding: 80, color: '#9ca3af' }}>
            <div style={{ fontSize: 64, marginBottom: 16 }}>🔍</div>
            <div style={{ fontSize: 20, fontWeight: 600, color: '#374151' }}>No results found</div>
            <div style={{ fontSize: 14, marginTop: 8 }}>Try a different search term or category</div>
          </div>
        ) : (
          <div style={S.grid}>
            {filtered.map(p => (
              <ProductCard key={p.item_id} product={p}
                onAddToCart={addToCart}
                onWishlist={toggleWishlist}
                isWishlisted={wishlist.has(p.item_id)} />
            ))}
          </div>
        )}
      </main>

      <Footer />

      <CartSidebar cart={cart} isOpen={cartOpen}
        onClose={() => setCartOpen(false)}
        onUpdateQty={updateQty}
        onRemove={id => setCart(prev => prev.filter(i => i.item_id !== id))}
        onCheckout={() => { setCartOpen(false); setCheckoutOpen(true) }} />

      {checkoutOpen && (
        <CheckoutModal cart={cart} onClose={() => setCheckoutOpen(false)} onSuccess={handleSuccess} />
      )}
    </>
  )
}

// ─────────────────────────────────────────────────────────────────
// Style objects
// ─────────────────────────────────────────────────────────────────
const S = {
  // Navbar
  navTop: { background: '#131921', padding: '10px 0' },
  navInner: { maxWidth: 1280, margin: '0 auto', padding: '0 16px', display: 'flex', alignItems: 'center', gap: 20 },
  logo: { display: 'flex', alignItems: 'center', gap: 8, textDecoration: 'none', flexShrink: 0 },
  searchWrap: { flex: 1, display: 'flex', borderRadius: 6, overflow: 'hidden', border: '2px solid #ff9900' },
  searchCat: { background: '#f3f4f6', border: 'none', padding: '0 10px', fontSize: 12, cursor: 'pointer', flexShrink: 0 },
  searchInput: { flex: 1, border: 'none', padding: '10px 14px', fontSize: 14, outline: 'none' },
  searchBtn: { background: '#ff9900', border: 'none', padding: '0 16px', cursor: 'pointer', color: '#131921', display: 'flex', alignItems: 'center' },
  navAction: { display: 'flex', flexDirection: 'column', cursor: 'pointer' },
  navActionSmall: { fontSize: 11, color: '#ccc' },
  navActionBig: { fontSize: 13, fontWeight: 700, color: '#fff' },
  cartIconBtn: { background: 'none', border: 'none', cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 },
  cartIconWrap: { position: 'relative', display: 'inline-flex' },
  cartBadge: { position: 'absolute', top: -8, right: -8, background: '#ff9900', color: '#131921', fontSize: 11, fontWeight: 800, width: 18, height: 18, borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center' },
  navLinks: { background: '#232f3e', padding: '6px 0' },
  navLink: { background: 'none', border: 'none', color: '#fff', fontSize: 13, fontWeight: 500, padding: '5px 12px', cursor: 'pointer', borderRadius: 3, display: 'flex', alignItems: 'center' },
  // Hero
  heroBanner: { position: 'relative', height: 400, display: 'flex', alignItems: 'center', overflow: 'hidden' },
  heroContent: { maxWidth: 1280, margin: '0 auto', padding: '0 48px', flex: 1, zIndex: 2 },
  heroTag: { display: 'inline-block', background: '#ff9900', color: '#131921', fontSize: 12, fontWeight: 700, padding: '4px 12px', borderRadius: 4, marginBottom: 12, textTransform: 'uppercase', letterSpacing: 1 },
  heroTitle: { fontSize: 42, fontWeight: 800, color: '#fff', marginBottom: 12, lineHeight: 1.2 },
  heroSub: { fontSize: 16, color: 'rgba(255,255,255,0.85)', marginBottom: 24, maxWidth: 460, lineHeight: 1.6 },
  heroCta: { background: '#ff9900', color: '#131921', border: 'none', padding: '14px 32px', fontSize: 15, fontWeight: 700, borderRadius: 6, cursor: 'pointer' },
  heroImgWrap: { position: 'absolute', right: 0, top: 0, bottom: 0, width: '45%', overflow: 'hidden' },
  heroImg: { width: '100%', height: '100%', objectFit: 'cover', opacity: 0.5 },
  heroDots: { position: 'absolute', bottom: 20, left: '50%', transform: 'translateX(-50%)', display: 'flex', gap: 8, zIndex: 3 },
  heroDot: { width: 8, height: 8, borderRadius: '50%', background: '#fff', border: 'none', cursor: 'pointer', transition: 'opacity .3s' },
  // Deal strip
  dealStrip: { background: '#fff', borderBottom: '1px solid #e5e7eb', display: 'flex', justifyContent: 'center', gap: 48, padding: '12px 24px' },
  dealItem: { display: 'flex', alignItems: 'center', gap: 10 },
  // Category bar
  catBar: { background: '#fff', borderBottom: '2px solid #e5e7eb', padding: '8px 0' },
  catInner: { maxWidth: 1280, margin: '0 auto', padding: '0 16px', display: 'flex', gap: 4, overflowX: 'auto' },
  catBtn: { display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4, padding: '8px 16px', border: '2px solid transparent', borderRadius: 8, cursor: 'pointer', background: 'none', minWidth: 80, transition: 'all .15s', color: '#374151' },
  catBtnActive: { borderColor: '#ff9900', background: '#fff9f0', color: '#d97706' },
  // Results bar
  resultsBar: { display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 20, padding: '12px 0' },
  sortSelect: { padding: '6px 12px', borderRadius: 6, border: '1px solid #d1d5db', fontSize: 13, cursor: 'pointer', background: '#fff' },
  // Product grid & card
  grid: { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 20 },
  card: { background: '#fff', border: '1px solid #e5e7eb', borderRadius: 12, overflow: 'hidden', transition: 'box-shadow .2s, transform .2s', boxShadow: '0 1px 4px rgba(0,0,0,.06)', cursor: 'pointer' },
  cardImg: { position: 'relative', height: 220, background: '#f8f9fa', overflow: 'hidden', display: 'flex', alignItems: 'center', justifyContent: 'center' },
  cardImgEl: { width: '100%', height: '100%', objectFit: 'cover', transition: 'transform .3s' },
  badge: { position: 'absolute', top: 10, left: 10, color: '#fff', fontSize: 11, fontWeight: 700, padding: '3px 8px', borderRadius: 4, zIndex: 1, textTransform: 'uppercase', letterSpacing: 0.5 },
  wishBtn: { position: 'absolute', top: 10, right: 10, background: 'rgba(255,255,255,0.9)', border: 'none', borderRadius: '50%', width: 32, height: 32, display: 'flex', alignItems: 'center', justifyContent: 'center', cursor: 'pointer', zIndex: 1, boxShadow: '0 1px 4px rgba(0,0,0,.12)' },
  cardBody: { padding: 16 },
  cardBrand: { fontSize: 11, fontWeight: 700, color: '#6b7280', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 2 },
  cardName: { fontSize: 15, fontWeight: 700, color: '#111827', marginBottom: 4, lineHeight: 1.3, display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden' },
  cardDesc: { fontSize: 12, color: '#6b7280', lineHeight: 1.5, display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflow: 'hidden', marginBottom: 0 },
  priceRow: { display: 'flex', alignItems: 'baseline', gap: 8, margin: '10px 0 4px' },
  price: { fontSize: 20, fontWeight: 800, color: '#111827' },
  origPrice: { fontSize: 13, color: '#9ca3af', textDecoration: 'line-through' },
  discBadge: { fontSize: 12, fontWeight: 700, color: '#388e3c', background: '#f0fdf4', padding: '2px 6px', borderRadius: 4 },
  delivery: { marginBottom: 14, minHeight: 18 },
  addBtn: { width: '100%', background: '#ff9900', color: '#131921', border: 'none', borderRadius: 8, padding: '10px 0', fontSize: 14, fontWeight: 700, cursor: 'pointer', transition: 'background .15s' },
  addBtnDisabled: { background: '#e5e7eb', color: '#9ca3af', cursor: 'not-allowed' },
  // Cart
  overlay: { position: 'fixed', inset: 0, background: 'rgba(0,0,0,.45)', zIndex: 200 },
  cart: { position: 'fixed', top: 0, width: 460, maxWidth: '95vw', height: '100vh', background: '#fff', boxShadow: '0 0 40px rgba(0,0,0,.2)', zIndex: 201, display: 'flex', flexDirection: 'column', transition: 'right .3s ease' },
  cartHead: { display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', padding: '20px 24px', borderBottom: '1px solid #e5e7eb' },
  cartEmpty: { flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center' },
  cartList: { flex: 1, overflowY: 'auto', padding: '12px 24px', listStyle: 'none' },
  cartItem: { display: 'flex', gap: 14, padding: '14px 0', borderBottom: '1px solid #f3f4f6' },
  cartItemImg: { width: 64, height: 64, objectFit: 'cover', borderRadius: 8, border: '1px solid #e5e7eb', flexShrink: 0 },
  qtyWrap: { display: 'flex', alignItems: 'center', gap: 4, border: '1px solid #e5e7eb', borderRadius: 6, overflow: 'hidden' },
  qtyBtn: { width: 28, height: 28, border: 'none', background: '#f9fafb', cursor: 'pointer', fontSize: 15, fontWeight: 700, display: 'flex', alignItems: 'center', justifyContent: 'center' },
  removeBtn: { background: 'none', border: 'none', fontSize: 12, color: '#3b82f6', cursor: 'pointer', textDecoration: 'underline', padding: '0 4px' },
  cartFoot: { padding: '16px 24px', borderTop: '1px solid #e5e7eb', background: '#fff' },
  checkoutBtn: { width: '100%', background: '#ff9900', color: '#131921', border: 'none', borderRadius: 8, padding: '14px 0', fontSize: 15, fontWeight: 800, cursor: 'pointer' },
  closeBtn: { background: 'none', border: 'none', fontSize: 20, cursor: 'pointer', color: '#6b7280', lineHeight: 1 },
  // Modal
  modal: { background: '#fff', borderRadius: 16, width: 520, maxWidth: '95vw', maxHeight: '90vh', overflowY: 'auto', padding: 32, position: 'relative' },
  steps: { display: 'flex', alignItems: 'center', gap: 4, marginBottom: 24 },
  stepDot: { width: 24, height: 24, borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 12, fontWeight: 700, flexShrink: 0 },
  formGrid: { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, marginBottom: 20 },
  input: { padding: '11px 14px', border: '1px solid #d1d5db', borderRadius: 8, fontSize: 14, outline: 'none', width: '100%' },
  payMethod: { display: 'flex', alignItems: 'center', padding: '12px 14px', border: '2px solid #e5e7eb', borderRadius: 10, marginBottom: 10, cursor: 'pointer', transition: 'all .15s' },
  errBox: { background: '#fef2f2', border: '1px solid #fecaca', color: '#dc2626', padding: 12, borderRadius: 8, fontSize: 13, marginBottom: 16 },
  // Toast
  toast: { position: 'fixed', bottom: 24, left: '50%', transform: 'translateX(-50%)', background: '#1a1a2e', color: '#fff', padding: '12px 24px', borderRadius: 8, fontSize: 14, fontWeight: 600, display: 'flex', alignItems: 'center', gap: 8, zIndex: 400, boxShadow: '0 8px 24px rgba(0,0,0,.2)', animation: 'toastIn .3s ease', whiteSpace: 'nowrap' },
  // Footer
  footerBack: { background: '#37475a', height: 2 },
  footerMain: { background: '#232f3e', padding: '40px 0' },
  footerGrid: { maxWidth: 1280, margin: '0 auto', padding: '0 24px', display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 32 },
  footerHead: { color: '#fff', fontSize: 14, fontWeight: 700, marginBottom: 12 },
  footerLink: { display: 'block', color: '#ccc', fontSize: 13, marginBottom: 8, textDecoration: 'none' },
  footerBottom: { background: '#131921', textAlign: 'center', padding: '24px', color: '#fff' },
}

// ─────────────────────────────────────────────────────────────────
// Global CSS  (keyframes + hover effects that can't be inline)
// ─────────────────────────────────────────────────────────────────
const css = `
  *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif; background: #f5f5f5; color: #111827; -webkit-font-smoothing: antialiased; }
  @keyframes toastIn { from { opacity:0; transform:translateX(-50%) translateY(12px); } to { opacity:1; transform:translateX(-50%) translateY(0); } }
  .product-card:hover img { transform: scale(1.05); }
  nav a:hover { color: #fff; }
  button:focus-visible { outline: 2px solid #ff9900; outline-offset: 2px; }
  select:focus, input:focus { border-color: #ff9900 !important; box-shadow: 0 0 0 2px rgba(255,153,0,.2); }
  ::-webkit-scrollbar { width: 6px; }
  ::-webkit-scrollbar-track { background: #f1f1f1; }
  ::-webkit-scrollbar-thumb { background: #ccc; border-radius: 3px; }
  @media (max-width: 768px) {
    .hero-title { font-size: 28px !important; }
    .footer-grid { grid-template-columns: 1fr 1fr !important; }
    .deal-strip { flex-wrap: wrap; gap: 16px; }
  }
`
