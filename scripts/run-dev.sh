#!/bin/bash
# Start local Supabase dev + Vercel dev
set -e
echo "Starting CleanMatch dev environment..."
supabase start 2>/dev/null || supabase start
echo "Supabase running. Functions available at http://localhost:54321/functions/v1"
echo "Run 'supabase functions serve quote' to test functions locally."
echo "Deploy with: supabase deploy"
echo "Vercel deploy: vercel --prod"