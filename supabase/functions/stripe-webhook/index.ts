import { serve } from 'https://deno.land/std@0.178.0/http/server.ts'
import { createClient } from 'https://esm.sh/@supabase/supabase-js@2.39.0'
import Stripe from 'https://esm.sh/stripe@13.9.0?target=deno'

const stripe = new Stripe(Deno.env.get('STRIPE_SECRET_KEY')!, { apiVersion: '2023-10-16' })
const supabase = createClient(
  Deno.env.get('SUPABASE_URL')!, Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')!
)
const webhookSecret = Deno.env.get('STRIPE_WEBHOOK_SECRET')!

serve(async (req) => {
  const signature = req.headers.get('stripe-signature')
  if (!signature) return new Response('No signature', { status: 400 })

  const body = await req.text()
  let event
  try {
    event = stripe.webhooks.constructEvent(body, signature, webhookSecret)
  } catch (e) {
    return new Response('Invalid signature: ' + e.message, { status: 400 })
  }

  if (event.type === 'payment_intent.succeeded') {
    const pi = event.data.object
    const leadId = pi.metadata?.lead_id
    if (leadId) {
      await supabase.from('leads').update({ charge_status: 'captured' }).eq('id', leadId)
      await supabase.from('payments').update({ status: 'completed', stripe_transfer_id: pi.charges?.data?.[0]?.id }).eq('stripe_charge_id', pi.id)
    }
  }

  if (event.type === 'payment_intent.payment_failed') {
    const pi = event.data.object
    const leadId = pi.metadata?.lead_id
    if (leadId) {
      await supabase.from('leads').update({ charge_status: 'failed' }).eq('id', leadId)
      await supabase.from('payments').update({ status: 'failed' }).eq('stripe_charge_id', pi.id)
    }
  }

  return new Response(JSON.stringify({ received: true }), { status: 200 })
})