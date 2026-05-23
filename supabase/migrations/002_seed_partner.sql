insert into public.partners (name, email, phone, city, state, zip, status, api_key, fee_per_lead, rating, review_count, flat_rate_1bed, flat_rate_2bed, flat_rate_3bed, webhook_url)
values (
  'Sparkle Maid Co', 'partners@sparklemaid.test', '+1-555-0100',
  'Houston', 'TX', '77001',
  'active',
  'pk_test_' || encode(gen_random_uuid()::text::bytea, 'base64'),
  25.00, 4.8, 120, 95.00, 120.00, 150.00,
  'https://your-webhook-endpoint.com/catch'
);