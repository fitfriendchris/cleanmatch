import { serve } from 'https://deno.land/std@0.178.0/http/server.ts'
import { createClient } from 'https://esm.sh/@supabase/supabase-js@2.39.0'
import { corsHeaders } from '../_shared/cors.ts'

const supabase = createClient(
  Deno.env.get('SUPABASE_URL')!,
  Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')!
)

serve(async (req) => {
  if (req.method === 'OPTIONS') return new Response(null, { headers: corsHeaders })

  try {
    const body = await req.json()
    const { zip, service_type, bedrooms, bathrooms, name, phone, email, utm } = body

    // 1. Store lead
    const { data: lead, error: leadErr } = await supabase
      .from('leads')
      .insert({ zip, service_type, bedrooms: parseInt(bedrooms||0), bathrooms: parseInt(bathrooms||0),
        name, phone, email, utm_source: new URLSearchParams(utm).get('utm_source'),
        utm_medium: new URLSearchParams(utm).get('utm_medium'),
        status: 'new' })
      .select()
      .single()

    if (leadErr) throw leadErr

    // 2. Match partners in zip + nearby (same city/state)
    const { data: partners } = await supabase
      .from('partners')
      .select('*')
      .eq('status', 'active')
      .ilike('zip', zip + '%')
      .order('rating', { ascending: false })
      .limit(5)

    // 3. Fallback to coverage radius (if no exact zip match)
    let matchSet = partners || []
    if (matchSet.length === 0) {
      const { data: nearby } = await supabase
        .from('partners')
        .select('*')
        .eq('status', 'active')
        .order('rating', { ascending: false })
        .limit(5)
      matchSet = nearby || []
    }

    // 4. Score + price
    const bedKey = `flat_rate_${Math.min(parseInt(bedrooms||1),5)}bed`
    const scored = matchSet.map(p => {
      let est = parseFloat(p[bedKey] || p.flat_rate_1bed)
      if (service_type === 'deep') est *= parseFloat(p.deep_clean_multiplier || 1.5)
      if (service_type === 'move') est *= parseFloat(p.move_clean_multiplier || 2.0)
      if (service_type === 'recurring') est *= (1 - (p.recurring_discount_percent||0)/100)

      const score = (p.rating||5.0)*20 + (p.review_count||0)*0.01 - Math.max(0, est-100)*0.3
      return {
        partner_id: p.id,
        name: p.name,
        rating: p.rating,
        reviews: p.review_count,
        est_price: Math.round(est),
        score: parseFloat(score.toFixed(2))
      }
    }).sort((a,b) => b.score - a.score).slice(0,3)

    // 5. Persist matches
    for (const m of scored) {
      await supabase.from('matches').insert({
        lead_id: lead.id, partner_id: m.partner_id, est_price: m.est_price, score: m.score
      })
    }

    // 6. Update lead status
    await supabase.from('leads').update({ status: scored.length ? 'matched' : 'no-coverage' }).eq('id', lead.id)

    // 7. Auto-notify top partner (webhook)
    if (scored.length > 0) {
      const top = matchSet.find(p => p.id === scored[0].partner_id)
      if (top?.webhook_url) {
        await fetch(top.webhook_url, {
          method: 'POST',
          headers: {'Content-Type':'application/json'},
          body: JSON.stringify({ event: 'lead.new', lead: { id: lead.id, name, phone, zip }, est_price: scored[0].est_price })
        }).catch(() => {})
      }
    }

    return new Response(JSON.stringify({ lead_id: lead.id, matches: scored }), {
      headers: { ...corsHeaders, 'Content-Type': 'application/json' }
    })

  } catch (err) {
    return new Response(JSON.stringify({ error: err.message }), {
      status: 500, headers: { ...corsHeaders, 'Content-Type': 'application/json' }
    })
  }
})