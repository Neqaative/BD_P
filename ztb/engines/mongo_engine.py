"""24 CRUD scenarios for MongoDB (document model).

customers embed KYC + accounts + cards; transactions embed a customer/card/
merchant snapshot and the ledger entries. See data_model/mongodb.js.
"""
from datetime import datetime

from pymongo import UpdateOne

from .. import db


def tx_doc(t, ledger=()):
    return {
        "_id": t["transaction_id"], "account_id": t["account_id"], "channel": t["channel"],
        "amount": t["amount"], "currency_code": t["currency_code"], "amount_base": t["amount_base"],
        "fee": t["fee"], "status": t["status"], "created_at": t["created_at"],
        "customer": {"customer_id": t["customer_id"], "segment": t["customer_segment"],
                     "country_code": t["customer_country"]},
        "card": {"card_id": t["card_id"], "brand": t["card_brand"], "card_type": t["card_type"]},
        "merchant": {"merchant_id": t["merchant_id"], "name": t["merchant_name"], "mcc": t["merchant_mcc"],
                     "country_code": t["merchant_country"]},
        "ledger": [ledger_doc(e) for e in ledger],
    }


def ledger_doc(e):
    return {k: e[k] for k in ("entry_id", "account_id", "direction", "entry_type", "amount", "booked_at")}


def as_dt(d):
    return datetime(d.year, d.month, d.day)


class Mongo:
    def __init__(self):
        self.db = db.mongo_connect()

    def run(self, sid, p):
        return getattr(self, sid)(p)

    # ---------------------------------------------------------------- CREATE
    def C1(self, p):
        doc = {"_id": p["customer_id"], **{k: v for k, v in p.items() if k != "customer_id"},
               "kyc": [], "accounts": []}
        doc["birth_date"] = as_dt(p["birth_date"])
        self.db.customers.insert_one(doc)
        return 1

    def C2(self, p):
        self.db.transactions.insert_one(tx_doc(p))
        return 1

    def C3(self, p):
        return len(self.db.transactions.insert_many([tx_doc(t) for t in p["rows"]], ordered=False).inserted_ids)

    def C4(self, p):  # ledger is embedded: one single-document (atomic) write, no transaction needed
        self.db.transactions.insert_one(tx_doc(p["tx"], p["ledger"]))
        return 1

    def C5(self, p):  # ledger entries for existing transactions = $push into the parent documents
        ops =[UpdateOne({"_id": e["transaction_id"]}, {"$push": {"ledger": ledger_doc(e)}}) for e in p["rows"]]
        return self.db.transactions.bulk_write(ops, ordered=False).modified_count

    def C6(self, p):
        self.db.fraud_alerts.insert_one({"_id": p["alert_id"], **{k: v for k, v in p.items() if k != "alert_id"}})
        return 1

    # ---------------------------------------------------------------- READ
    def R1(self, p):
        return int(self.db.transactions.find_one({"_id": p["transaction_id"]}) is not None)

    def R2(self, p):
        return len(list(self.db.transactions.find({"account_id": p["account_id"]})
                        .sort("created_at", -1).limit(50)))

    def R3(self, p):
        return len(list(self.db.transactions.find({"status": p["status"],
                                                   "created_at": {"$gte": p["from"], "$lt": p["to"]}})))

    def R4(self, p):  # everything is already in the transaction documents
        return len(list(self.db.transactions.find(
            {"account_id": p["account_id"], "created_at": {"$gte": p["from"], "$lt": p["to"]}},
            {"ledger": 0}).sort("created_at", -1)))

    def R5(self, p):
        return len(list(self.db.transactions.aggregate([
            {"$match": {"merchant.country_code": p["country"], "created_at": {"$gte": p["from"], "$lt": p["to"]}}},
            {"$group": {"_id": {"$dateTrunc": {"date": "$created_at", "unit": "day"}},
                        "volume": {"$sum": "$amount_base"}, "cnt": {"$sum": 1}}},
            {"$sort": {"_id": 1}}])))

    def R6(self, p):
        return len(list(self.db.fraud_alerts.find(
            {"status": "OPEN", "score": {"$gt": p["min_score"]}, "created_at": {"$gte": p["from"], "$lt": p["to"]}})
            .sort("score", -1)))

    # ---------------------------------------------------------------- UPDATE
    def U1(self, p):
        return self.db.transactions.update_one({"_id": p["transaction_id"]},
                                               {"$set": {"status": p["status"]}}).modified_count

    def U2(self, p):  # account is embedded in the customer: positional $inc (atomic)
        return self.db.customers.update_one({"accounts.account_id": p["account_id"]},
                                            {"$inc": {"accounts.$.balance": -p["delta"]}}).modified_count

    def U3(self, p):
        return self.db.transactions.update_many(
            {"status": "PENDING", "created_at": {"$gte": p["from"], "$lt": p["to"]}},
            {"$set": {"status": "EXPIRED"}}).modified_count

    def U4(self, p):
        return self.db.customers.update_one({"_id": p["customer_id"]},
                                            {"$set": {"accounts.$[].cards.$[].status": "BLOCKED"}}).modified_count

    def U5(self, p):  # 1 row in RDBMS = customer + every transaction snapshot here
        n = self.db.customers.update_one({"_id": p["customer_id"]}, {"$set": {"segment": p["segment"]}}).modified_count
        return n + self.db.transactions.update_many({"customer.customer_id": p["customer_id"]},
                                                    {"$set": {"customer.segment": p["segment"]}}).modified_count

    def U6(self, p):
        return self.db.fraud_alerts.update_many(
            {"rule_code": p["rule_code"], "status": "OPEN", "created_at": {"$gte": p["from"], "$lt": p["to"]}},
            {"$set": {"status": "DISMISSED"}}).modified_count

    # ---------------------------------------------------------------- DELETE
    def D1(self, p):  # ledger goes with the document; alerts deleted by hand (no cascade)
        n = self.db.transactions.delete_one({"_id": p["transaction_id"]}).deleted_count
        return n + self.db.fraud_alerts.delete_many({"transaction_id": p["transaction_id"]}).deleted_count

    def D2(self, p):
        return self.db.fraud_alerts.delete_many({"created_at": {"$gte": p["from"], "$lt": p["to"]}}).deleted_count

    def D3(self, p):  # $pull card from the embedded array + "SET NULL" on transaction snapshots
        n = self.db.customers.update_one({"accounts.cards.card_id": p["card_id"]},
                                         {"$pull": {"accounts.$[].cards": {"card_id": p["card_id"]}}}).modified_count
        return n + self.db.transactions.update_many({"card.card_id": p["card_id"]},
                                                    {"$set": {"card": None}}).modified_count

    def D4(self, p):
        cust = self.db.customers.find_one({"_id": p["customer_id"]}, {"accounts.account_id": 1})
        if not cust:
            return 0
        acc_ids = [a["account_id"] for a in cust.get("accounts", [])]
        tx_ids = [d["_id"] for d in self.db.transactions.find({"account_id": {"$in": acc_ids}}, {"_id": 1})]
        n = self.db.fraud_alerts.delete_many({"transaction_id": {"$in": tx_ids}}).deleted_count
        n += self.db.transactions.delete_many({"_id": {"$in": tx_ids}}).deleted_count
        return n + self.db.customers.delete_one({"_id": p["customer_id"]}).deleted_count

    def D5(self, p):
        return self.db.fx_rates.delete_many({"rate_date": p["rate_dt"]}).deleted_count

    def D6(self, p):
        n = self.db.transactions.delete_many({"_id": {"$in": p["ids"]}}).deleted_count
        return n + self.db.fraud_alerts.delete_many({"transaction_id": {"$in": p["ids"]}}).deleted_count

    # ---------------------------------------------------------------- plans / indexes
    def explain(self, sid, p):
        """Run the scenario with the database profiler on (level 2) and report each operation's plan."""
        self.db.command("profile", 0)
        self.db.system.profile.drop()
        self.db.command("profile", 2)
        try:
            self.run(sid, p)
        finally:
            self.db.command("profile", 0)
        out = []
        for e in self.db.system.profile.find({"ns": {"$not": {"$regex": r"\.system\."}}}).sort("ts", 1).limit(20):
            out.append(f"-- {e.get('op')} {e.get('ns')}  {e.get('command', {}).get('filter', '')}".rstrip())
            for k in ("planSummary", "keysExamined", "docsExamined", "nreturned", "nModified", "ndeleted",
                      "ninserted", "millis"):
                if k in e:
                    out.append(f"   {k}: {e[k]}")
        return "\n".join(out)

    def create_indexes(self):
        db.mongo_create_indexes(self.db)

    def drop_indexes(self):
        db.mongo_drop_indexes(self.db)

    def close(self):
        self.db.client.close()
