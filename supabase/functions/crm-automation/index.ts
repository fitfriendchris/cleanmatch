import { serve } from 'https://deno.land/std@0.178.0/http/server.ts'
import { createClient } from 'https://esm.sh/@supabase/supabase-js@2.39.0'
import { corsHeaders } from '../_shared/cors.ts'

const supabase = createClient(
  Deno.env.get('SUPABASE_URL')!, Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')!
)

serve(async (req) => {
  if (req.method === 'OPTIONS') return new Response(null, { headers: corsHeaders })

  try {
    // Send all touchpoints scheduled for now or past
    const { data: touches, error } = await supabase
      .from('touchpoints')
      .select('*, leads(*)')
      .lte('scheduled_at', new Date().toISOString())
      .eq('status', 'scheduled')
      .limit(100)

    if (error) throw error

    for (const t of touches || []) {
      try {
        if (t.channel === 'email') {
          await fetch('https://api.resend.com/emails', {
            method: 'POST',
            headers: {
              'Authorization': `Bearer ${Deno.env.get('RESEND_API_KEY')}`,
              'Content-Type': 'application/json'
            },
            body: JSON.stringify({
              from: 'alerts@cleanmatch.io',
              to: t.leads.email,
              subject: t.step === 1 ? 'Your Cleaning Request Was Sent' : 'How Was Your Cleaning?',
              html: `<p>${t.content}</p>`
            })
          })
          await supabase.from('touchpoints').update({ status: 'sent', sent_at: new Date().toISOString() }).eq('id', t.id)
        }

        if (t.channel === 'sms') {
          await fetch('https://api.twilio.com/2010-04-01/Accounts/' + Deno.env.get('TWILIO_SID') + '/Messages.json', {
            method: 'POST',
            headers: {
              'Authorization': 'Basic ' + btoa(Deno.env.get('TWILIO_SID') + ':' + Deno.env.get('TWILIO_TOKEN')),
              'Content-Type': 'application/x-www-form-urlencoded'
            },
            body: new URLSearchParams({ From: Deno.env.get('TWILIO_FROM')!, To: t.leads.phone, Body: t.content })
          })
          await supabase.from('touchpoints').update({ status: 'sent', sent_at: new Date().toISOString() }).eq('id', t.id)
        }
      } catch(e) {
        console.error('Touchpoint failed', t.id, e.message)
        await supabase.from('touchpoints').update({ status: 'failed' }).eq('id', t.id)
      }
    }

    return new Response(JSON.stringify({ processed: touches?.length || 0 }), {
      headers: { ...corsHeaders, 'Content-Type': 'application/json' }
    })

  } catch (err) {
    return new Response(JSON.stringify({ error: err.message }), {
      status: 500, headers: { ...corsHeaders, 'Content-Type': 'application/json' }
    })
  }
})