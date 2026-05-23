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
    const { lead_id, partner_api_key, action, notes } = await req.json()

    const { data: lead } = await supabase.from('leads').select('*').eq('id', lead_id).single()
    if (!lead) throw new Error('Lead not found')

    const { data: partner } = await supabase.from('partners').select('*').eq('id', lead.matched_partner_id).single()
    if (!partner || partner.api_key !== partner_api_key) throw new Error('Invalid partner credentials')

    if (action === 'accept') {
      // Capture the authorized hold
      if (lead.stripe_charge_id && lead.charge_status === 'authorized') {
        await stripe.paymentIntents.capture(lead.stripe_charge_id)
        await supabase.from('leads').update({ status: 'booked', charge_status: 'captured' }).eq('id', lead_id)
        await supabase.from('payments').update({ status: 'completed' }).eq('stripe_charge_id', lead.stripe_charge_id)
        await supabase.from('matches').update({ partner_accepted: true, partner_responded_at: new Date().toISOString() }).eq('lead_id', lead_id).eq('partner_id', partner.id)
      }

      // Notify customer
      await fetch('https://api.resend.com/emails', {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${Deno.env.get('RESEND_API_KEY')}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({
          from: 'confirm@cleanmatch.io',
          to: lead.email,
          subject: `Booking Confirmed with ${partner.name}`,
          html: `<h2>Confirmed!</h2><p>${partner.name} has accepted your ${lead.service_type} cleaning request.<br/><strong>Phone:</strong> ${partner.phone}</p>`
        })
      }).catch(() => {})

    } else if (action === 'reject') {
      // Release hold so partner is not charged for a bad lead
      if (lead.stripe_charge_id) {
        await stripe.paymentIntents.cancel(lead.stripe_charge_id)
        await supabase.from('leads').update({ status: 'cancelled', charge_status: 'refunded', matched_partner_id: null }).eq('id', lead_id)
        await supabase.from('payments').update({ status: 'refunded' }).eq('stripe_charge_id', lead.stripe_charge_id)
        await supabase.from('matches').update({ partner_accepted: false, partner_responded_at: new Date().toISOString() }).eq('lead_id', lead_id).eq('partner_id', partner.id)
      }
    }

    return new Response(JSON.stringify({ success: true, lead_id, status: action }), {
      headers: { ...corsHeaders, 'Content-Type': 'application/json' }
    })

  } catch (err) {
    return new Response(JSON.stringify({ error: err.message }), {
      status: 500, headers: { ...corsHeaders, 'Content-Type': 'application/json' }
    })
  }
})