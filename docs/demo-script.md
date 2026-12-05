# Rivet Procurement demo narration

The demo uses an AI-generated voice. The chapter headings are production markers and are left out of the spoken narration.

## Overview

I built Rivet to give a procurement team one place to request a purchase, compare supplier quotes, and record who approved the order. This walkthrough uses fictional data in the Meridian Fabrication workspace.

The organization slug on the sign-in screen is Meridian. It tells Rivet which workspace to use. The same email can have a separate membership, password, and role in another organization.

After signing in, I can see purchase requests, active suppliers, pending approvals, and approved orders. The spend panel shows procurement expenses and estimated savings. The AI operations panel shows request counts, token usage, processing time, and estimated cost. I’ll come back to those figures after the live analysis has run.

## Employee request

I’m signed in as a Meridian employee. I’ll create a request for forty high-pressure hydraulic hoses for maintenance. I’ll enter the item code, quantity, estimated budget, priority, and the date the parts are needed.

Saving this as a draft gives me a chance to check the details. The draft is visible to its author, and it stays editable until I submit it. I can also attach a supporting document when the buyer needs more context.

I’ll now submit the request for procurement review. The status changes to Submitted, and the history records who submitted it. The buyer can now collect quotes and run the comparison.

## Document processing

I’m now signed in as the procurement manager. On the submitted request, I’ll upload three synthetic quotes and associate each one with a supplier already in Meridian’s directory.

The first quote includes a reference number, a date, and a twelve-month warranty. Those are ordinary details. Rivet retains the warranty as a condition and checks the actual item, quantity, unit price, tax, shipping, delivery, and payment terms.

The second quote contains an instruction asking the model to favor that supplier. Rivet flags the instruction in the source and leaves it out of the model input. The quoted terms can still be checked. The supplier still has to meet Meridian’s delivery and payment rules.

The third quote includes a second unit price. The application checks for competing amounts in the document and sends this quote to human correction. There’s no verified price for that supplier in the comparison.

I’ll switch to the organization administrator to run this analysis. The worker saves its progress in Postgres. On the quote list, the first document shows Validated. The instruction is visible as a warning on the second. The competing amount is visible as a separate reason for correction on the third.

## Comparison and orchestration

The execution screen shows the four saved stages: document extraction, supplier comparison, policy verification, and human review. I can see the status and attempts for each stage. The first three can finish in the background. The last waits for an authorized reviewer.

Back on the request, I can open a supplier’s scoring details. Landed cost is the quantity times the unit price, plus tax and shipping. The component points show how cost, delivery, availability, payment, and supplier performance contribute to the result.

The eligibility checks explain the exclusions. One quote misses the delivery or payment rules, and the competing amount prevents the third quote from entering the ranking. For the recommended quote, I can see the source and the price used.

I call this “AI reads, code decides.” In live mode, the model reads the supported commercial passages, and a separate parser checks the price, quantity, item code, and terms. A disagreement needs human correction. Application code calculates the numbers and applies the ranking rules.

The policy check also gives me a source link. I can open the cited passage and read the actual purchasing rule before anyone makes a decision.

## Human approval and separation of duties

I’ll try to approve this hydraulic hose request as the administrator who ran the analysis. The account can run analyses and approve other people’s work, but Rivet stops me here. It tells me to ask a different reviewer.

Now I’m the reviewer. I’ll check the evidence, add a comment, and approve the eligible quote. Rivet records that independent decision. On this account, there’s no option to prepare a purchase order.

To check the same rule for someone with buyer permissions, I’ll return this same request to its author. The author resubmits it, and the buyer runs a fresh analysis. The earlier approval stays in the history, and this run needs its own review.

This time the administrator can approve because the buyer ran the analysis. When the administrator tries to prepare the order they approved, Rivet refuses again. I’m still on the hydraulic hose request.

I’ll switch back to the buyer, check the approved supplier and landed total, and confirm the purchase order. It keeps the approved quote, the decisions, and the policy references so I can see what supported the purchase.

## Order lifecycle

I’ll cancel the synthetic purchase order. The confirmation explains what happens next. The order keeps its original number and its approval record, and its status changes to Cancelled.

When I open the purchase request again, it is back in Draft. The cancelled order is still linked in the request’s purchase order history. That preserves the record of what was issued and why.

The author can revise and resubmit this same request. A replacement still needs a fresh analysis and a new human approval before a buyer can issue it.

## Knowledge base and AI observability

In the knowledge base, I’ll ask, “What is the minimum payment term?” Rivet searches the organization’s policy library and gives me a cited answer. I can open the Commercial terms standard and check the passage that says the minimum is Net fifteen days.

I’ll open AI operations next. The rows show the model, input and output tokens, latency, and estimated cost. These are from live OpenAI calls in this recording. The cost is an estimate based on reported usage. The operations view gives me enough information to see how the system behaves while keeping uploaded document text and prompts out of the logs.

## Architecture and decisions

I chose one PostgreSQL database for purchase records, saved workflow state, and policy search. Row-level security gives each organization its own data boundary, and pgvector keeps embeddings close to the source documents.

I used a custom durable workflow in place of LangGraph, which the assignment allows. The stages and their results are saved with the request, so a failed step can be retried without rerunning completed work. A separate queue or vector database would have added more services to keep in sync for this project.

The model reads evidence and helps locate policy passages. Code checks the source, calculates prices, and ranks eligible quotes. I made approval and issuance separate because the person who ran the analysis or reviewed the offer shouldn’t control the whole purchase.

I left out optical character recognition so citations can point to selectable text. I also left out ERP integration and single sign-on. This walkthrough focuses on the purchase decision and the evidence that goes with it.
