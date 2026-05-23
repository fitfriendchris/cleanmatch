
export const CONFIG = {
  supabaseUrl: import.meta.env?.VITE_SUPABASE_URL || 'https://YOUR_PROJECT.supabase.co',
  supabaseAnonKey: import.meta.env?.VITE_SUPABASE_ANON_KEY || 'YOUR_ANON_KEY',
  apiBase: import.meta.env?.VITE_API_BASE || 'https://YOUR_PROJECT.supabase.co/functions/v1',
  stripePublishableKey: import.meta.env?.VITE_STRIPE_PK || 'YOUR_STRIPE_PK',
  feePerLead: 25.00,
  partnerAcceptWindowMinutes: 5
}
