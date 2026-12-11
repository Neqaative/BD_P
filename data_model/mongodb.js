// =====================================================================
// Fintech model - MongoDB 8 (document model)
// 5 collections. Data that is read together is embedded together.
// This file documents the document shapes and the indexes; the Python
// loader (ztb/load.py) and benchmark (ztb/engines/mongo.py) use the same.
// =====================================================================

// customers: customer + KYC history + accounts + cards in ONE document
// {
//   _id: 123,                                  // customer_id
//   first_name, last_name, email, phone, birth_date, country_code, segment, created_at,
//   kyc: [ { kyc_id, document_type, document_number, status, risk_level, submitted_at, verified_at } ],
//   accounts: [ { account_id, iban, currency_code, balance, credit_limit, status, opened_at,
//                 cards: [ { card_id, pan_masked, brand, card_type, status, expiry_date, issued_at } ] } ]
// }

// transactions: the denormalized fact; ledger entries embedded (always written together)
// {
//   _id: 987,                                  // transaction_id
//   account_id, channel, amount, currency_code, amount_base, fee, status, created_at,
//   customer: { customer_id, segment, country_code },          // snapshot (U5 must rewrite)
//   card:     { card_id, brand, card_type } | null,
//   merchant: { merchant_id, name, mcc, country_code } | null,
//   ledger:   [ { entry_id, account_id, direction, entry_type, amount, booked_at } ]
// }

// fraud_alerts: { _id: alert_id, transaction_id, rule_code, score, status, created_at }
// merchants:    { _id: merchant_id, name, mcc, country_code, city }
// fx_rates:     { _id: "EUR-PLN-2025-01-01", base_currency, quote_currency, rate_date, rate }

// ---------- "WITH INDEXES" phase (phase A has only the default _id indexes) ----------
db.transactions.createIndex({ account_id: 1, created_at: -1 });            // R2, R4, D4
db.transactions.createIndex({ status: 1, created_at: 1 });                 // R3, U3
db.transactions.createIndex({ "merchant.country_code": 1, created_at: 1 }); // R5
db.transactions.createIndex({ "customer.customer_id": 1 });                // U5
db.transactions.createIndex({ "card.card_id": 1 });                        // D3
db.customers.createIndex({ "accounts.account_id": 1 });                    // U2 (multikey)
db.customers.createIndex({ "accounts.cards.card_id": 1 });                 // D3 (multikey)
db.fraud_alerts.createIndex({ transaction_id: 1 });                        // D1, D4, D6
db.fraud_alerts.createIndex({ created_at: 1 });                            // D2
db.fraud_alerts.createIndex({ created_at: 1, score: -1 },
                            { partialFilterExpression: { status: "OPEN" } }); // R6 (partial)
db.fraud_alerts.createIndex({ rule_code: 1, status: 1, created_at: 1 });   // U6
db.fx_rates.createIndex({ rate_date: 1 });                                 // D5
