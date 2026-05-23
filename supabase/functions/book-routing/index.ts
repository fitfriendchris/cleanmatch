import { serve } from 'https://deno.land/std@0.178.0/http/server.ts'
import { createClient } from 'https://esm.sh/@supabase/supabase-js@2.39.0'
import Stripe from 'https://esm.sh/stripe@13.9.0?target=deno'
import { corsHeaders } from '../_shared/cors.ts'

const stripe = new Stripe(Deno.env.get('STRIPE_SECRET_KEY')!, { apiVersion: '2023-10-16' })
const supabase = createClient(
  Deno.env.get('SUPABASE_URL')!, Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')!
)

serve(async (req) => {
  if (req.method === 'OPTIONS') return new Response(null, { headers: corsHeaders })

  try {
    const { lead_id, partner_id } = await req.json()

    const { data: lead } = await supabase.from('leads').select('*').eq('id', lead_id).single()
    const { data: partner } = await supabase.from('partners').select('*').eq('id', partner_id).single()
    if (!lead || !partner) throw new Error('Lead or partner not found')

    const fee = partner.fee_per_lead || 25.00

    // 1. Stripe Hold (authorization only)
    const paymentIntent = await stripe.paymentIntents.create({
      amount: Math.round(fee * 100),
      currency: 'usd',
      payment_method_types: ['card'],
      capture_method: 'manual',
      metadata: { lead_id, partner_id, type: 'lead_fee' }
    })

    // 2. Update lead
    await supabase.from('leads').update({
      matched_partner_id: partner_id,
      status: 'sent',
      stripe_charge_id: paymentIntent.id,
      charge_status: 'authorized',
      fee_collected: fee
    }).eq('id', lead_id)

    // 3. Persist payment
    await supabase.from('payments').insert({
      lead_id, partner_id, amount: fee, currency: 'usd',
      stripe_charge_id: paymentIntent.id,
      type: 'lead_fee', status: 'pending'
    })

    // 4. Notify partner via webhook
    if (partner.webhook_url) {
      await fetch(partner.webhook_url, {
        method: 'POST', headers: {'Content-Type':'application/json'},
        body: JSON.stringify({ event: 'lead.booked', lead, est_price: lead.match_price, payment_intent_id: paymentIntent.id })
      }).catch(() => {})
    }

    // 5. Email partner (if no webhook / as backup)
    if (partner.email) {
      await fetch('https://api.resend.com/emails', {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${Deno.env.get('RESEND_API_KEY')}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({
          from: 'leads@cleanmatch.io',
          to: partner.email,
          subject: `New Booking Request from ${lead.name}`,
          html: `<h2>New Lead: ${lead.name}</h2><p>Phone: ${lead.phone}<br/>Service: ${lead.service_type}<br/>Zip: ${lead.zip}</p><p>Please confirm within 2 hours.</p>`
        })
      }).catch(() => {})
    }

    // 6. Queue CRM follow-up for customer
    await supabase.from('touchpoints').insert([
      { lead_id, step: 1, channel: 'email', content: 'Thank you for choosing ' + partner.name + '. They will contact you shortly.', scheduled_at: new Date(Date.now()+60000) },
      { lead_id, step: 2, channel: 'sms', content: `Hi ${lead.name}, your request was sent to ${partner.name}. Expect a call within 2 hours.`, scheduled_at: new Date(Date.now()+120000) },
      { lead_id, step: 3, channel: 'email', content: 'Just checking — did ' + partner.name + ' reach out? Reply HELP if not.', scheduled_at: new Date(Date.now()+6*3600000) },
      { lead_id, step: 4, channel: 'sms', content: `Quick check — was your cleaning completed? Leave a review: https://cleanmatch.io/r/${lead_id}`, scheduled_at: new Date(Date.now()+48*3600000) }
    ])

    return new Response(JSON.stringify({ success: true, payment_intent_client_secret: paymentIntent.client_secret }), {
      headers: { ...corsHeaders, 'Content-Type': 'application/json' }
    })

  } catch (err) {
    return new Response(JSON.stringify({ error: err.message }), {
      status: 500, headers: { ...corsHeaders, 'Content-Type': 'application/json' }
    })
  }
})