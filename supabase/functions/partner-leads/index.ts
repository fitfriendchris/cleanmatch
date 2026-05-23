import { serve } from 'https://deno.land/std@0.178.0/http/server.ts'
import { createClient } from 'https://esm.sh/@supabase/supabase-js@2.39.0'
import { corsHeaders } from '../_shared/cors.ts'

const supabase = createClient(
  Deno.env.get('SUPABASE_URL')!, Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')!
)

serve(async (req) => {
  if (req.method === 'OPTIONS') return new Response(null, { headers: corsHeaders })

  const apiKey = req.headers.get('x-api-key')
  if (!apiKey) return new Response(JSON.stringify({ error: 'Missing API key' }), {
    status: 401, headers: { ...corsHeaders, 'Content-Type': 'application/json' }
  })

  const { data: partner } = await supabase.from('partners').select('*').eq('api_key', apiKey).single()
  if (!partner) return new Response(JSON.stringify({ error: 'Invalid API key' }), {
    status: 403, headers: { ...corsHeaders, 'Content-Type': 'application/json' }
  })

  const { data: matches } = await supabase
    .from('matches')
    .select('*, leads(*)')
    .eq('partner_id', partner.id)
    .order('created_at', { ascending: false })
    .limit(50)

  const leads = (matches || []).map(m => ({
    id: m.leads.id,
    name: m.leads.name,
    phone: m.leads.phone,
    zip: m.leads.zip,
    service_type: m.leads.service_type,
    bedrooms: m.leads.bedrooms,
    bathrooms: m.leads.bathrooms,
    match_price: m.est_price,
    match_status: m.partner_accepted,
    created_at: m.created_at
  }))

  return new Response(JSON.stringify({ partner_name: partner.name, leads }), {
    headers: { ...corsHeaders, 'Content-Type': 'application/json' }
  })
})