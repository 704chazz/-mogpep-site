// netlify/functions/create-checkout-session.js
//
// Creates a real Stripe Checkout Session for a multi-item cart.
// Prices are looked up here, server-side, from PRODUCTS below —
// never trusted from the client — so someone editing the page's
// JS in devtools can't check out with a fake price.

const stripe = require('stripe')(process.env.STRIPE_SECRET_KEY);

const SITE_URL = process.env.SITE_URL || 'https://mogpep.com';

// Source of truth for prices/names. Keep this in sync with the
// product data in index.html. Prices are in cents.
const PRODUCTS = {
  ghkcu:       { name: 'GHK-CU',       price: 9000  },
  gt1500:      { name: 'GT1500',       price: 8000  },
  cjc1295:     { name: 'CJC-1295',     price: 9000  },
  ipamorelin:  { name: 'Ipamorelin',   price: 9000  },
  retatrutide: { name: 'Retatrutide',  price: 12000 },
  bb10:        { name: 'BPC-157 + TB-500 (BB10)', price: 11000 },
  mt2:         { name: 'MT2',          price: 6000  },
  klow80:      { name: 'KLOW80',       price: 16000 },
  motsc:       { name: 'MOTS-c',       price: 6000  },
  tesamorelin: { name: 'Tesamorelin',  price: 9000  },
  semax:       { name: 'Semax',        price: 7000  },
};

// Products that can't be bought right now. Keep in sync with STOCK in index.html.
const OUT_OF_STOCK = new Set(['gt1500']);

const JSON_HEADERS = { 'Content-Type': 'application/json' };

exports.handler = async (event) => {
  if (event.httpMethod !== 'POST') {
    return { statusCode: 405, body: 'Method Not Allowed' };
  }

  if (!process.env.STRIPE_SECRET_KEY) {
    return {
      statusCode: 500,
      body: JSON.stringify({ error: 'STRIPE_SECRET_KEY is not configured on the server.' }),
    };
  }

  const bad = (msg) => ({ statusCode: 400, headers: JSON_HEADERS, body: JSON.stringify({ error: msg }) });

  let cart;
  try {
    const raw = event.isBase64Encoded ? Buffer.from(event.body || '', 'base64').toString('utf8') : event.body;
    cart = JSON.parse(raw).items;
  } catch (e) {
    return bad('Invalid request body.');
  }

  if (!Array.isArray(cart) || cart.length === 0) return bad('Cart is empty.');
  if (cart.length > 20) return bad('Too many items in cart.');

  // Merge duplicate lines and validate everything before talking to Stripe.
  const merged = new Map();
  for (const item of cart) {
    if (!item || typeof item.id !== 'string' || !Object.prototype.hasOwnProperty.call(PRODUCTS, item.id)) {
      return bad('Your cart contains a product that is no longer available. Please remove it and try again.');
    }
    if (OUT_OF_STOCK.has(item.id)) {
      return bad(`${PRODUCTS[item.id].name} is out of stock. Please remove it from your cart.`);
    }
    const q = Number(item.quantity);
    if (!Number.isInteger(q) || q < 1 || q > 99) return bad('Invalid quantity.');
    merged.set(item.id, Math.min(99, (merged.get(item.id) || 0) + q));
  }

  const line_items = [];
  let totalQty = 0;
  for (const [id, quantity] of merged) {
    const product = PRODUCTS[id];
    totalQty += quantity;
    line_items.push({
      price_data: {
        currency: 'aud',
        product_data: { name: product.name },
        unit_amount: product.price,
      },
      quantity,
    });
  }

  // Site policy: 2+ vials ships free express; a single vial pays a flat
  // express fee. We only offer express shipping — no standard option.
  const isFreeShipping = totalQty >= 2;
  const shipping_options = [{
    shipping_rate_data: {
      type: 'fixed_amount',
      fixed_amount: { amount: isFreeShipping ? 0 : 1500, currency: 'aud' },
      display_name: isFreeShipping ? 'Free Express Shipping' : 'Express Shipping',
      delivery_estimate: {
        minimum: { unit: 'business_day', value: 1 },
        maximum: { unit: 'business_day', value: 3 },
      },
    },
  }];

  try {
    const session = await stripe.checkout.sessions.create({
      mode: 'payment',
      line_items,
      success_url: `${SITE_URL}/?checkout=success&session_id={CHECKOUT_SESSION_ID}`,
      cancel_url: `${SITE_URL}/?checkout=cancelled`,
      shipping_address_collection: { allowed_countries: ['AU'] },
      shipping_options,
      allow_promotion_codes: true,
    });

    return {
      statusCode: 200,
      body: JSON.stringify({ url: session.url }),
    };
  } catch (err) {
    console.error('Stripe error:', err);
    return {
      statusCode: 500,
      body: JSON.stringify({ error: 'Could not create checkout session.' }),
    };
  }
};
