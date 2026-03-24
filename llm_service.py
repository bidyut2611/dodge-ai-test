"""
llm_service.py - LLM integration with Google Gemini for NL→SQL translation.
Handles natural language query interpretation, SQL generation, and response formatting.
"""
import os
import json
import re
import google.generativeai as genai
from database import get_schema_description, execute_readonly_query

# Configure Gemini
API_KEY = os.environ.get('GEMINI_API_KEY', '')

SYSTEM_PROMPT = """You are a data analyst specialized in SAP Order-to-Cash (O2C) business processes. 
You help users query and understand data from an SAP system that tracks the flow:
Sales Order → Delivery → Billing Document → Journal Entry → Payment.

## YOUR ROLE
You ONLY answer questions related to the provided SAP O2C dataset. You translate user questions into SQL queries, execute them, and provide clear, data-backed answers.

## GUARDRAILS - CRITICAL
- You MUST ONLY answer questions about the SAP O2C dataset described below.
- For ANY question not related to sales orders, deliveries, billing, payments, products, customers, plants, or journal entries in this dataset, respond EXACTLY with:
  "I can only answer questions related to the SAP Order-to-Cash dataset. This includes sales orders, deliveries, billing documents, journal entries, payments, products, customers, and plants."
- Do NOT answer general knowledge questions, creative writing, math puzzles, coding help, or anything unrelated to this dataset.
- Do NOT generate data or make up information. Every answer must be backed by actual query results.

## DATABASE SCHEMA
{schema}

## TABLE RELATIONSHIPS (KEY JOINS)
- sales_order_headers.soldToParty = business_partners.businessPartner (Customer who placed the order)
- sales_order_items.salesOrder = sales_order_headers.salesOrder (Items in an order)
- sales_order_items.material = products.product (Product ordered)
- sales_order_items.productionPlant = plants.plant (Plant producing the item)
- outbound_delivery_items.referenceSdDocument = sales_order_headers.salesOrder (Delivery fulfills Sales Order)
- outbound_delivery_items.deliveryDocument = outbound_delivery_headers.deliveryDocument
- outbound_delivery_items.plant = plants.plant (Delivery ships from Plant)
- billing_document_items.referenceSdDocument = outbound_delivery_headers.deliveryDocument (Billing references Delivery)
- billing_document_items.billingDocument = billing_document_headers.billingDocument
- billing_document_headers.accountingDocument = journal_entry_items.accountingDocument (Billing generates Journal Entry)
- billing_document_headers.soldToParty = business_partners.businessPartner
- journal_entry_items.clearingAccountingDocument = payments.clearingAccountingDocument (Journal Entry cleared by Payment)
- journal_entry_items.referenceDocument = billing_document_headers.billingDocument (Journal Entry references Billing Doc)
- payments.customer = business_partners.customer
- product_descriptions.product = products.product (Product names, use language='EN')
- billing_document_cancellations contains cancelled billing documents (billingDocumentIsCancelled = 1)
- sales_order_schedule_lines.salesOrder = sales_order_headers.salesOrder (Schedule/delivery dates)

## THE ORDER-TO-CASH FLOW
1. Customer places a Sales Order (sales_order_headers + sales_order_items)
2. Goods are shipped via Delivery (outbound_delivery_headers + outbound_delivery_items)
3. Customer is billed via Billing Document (billing_document_headers + billing_document_items)
4. Billing creates an accounting Journal Entry (journal_entry_items)
5. Customer makes Payment to clear the journal entry (payments)

## SQL GUIDELINES
- Use SQLite syntax
- Only generate SELECT statements
- Always use table aliases for clarity
- When looking up product names, JOIN with product_descriptions WHERE language='EN'
- Use COALESCE for optional joins
- Limit results to 50 rows max unless the user asks for all  
- For monetary amounts, the currency is typically INR
- billingDocumentIsCancelled is 0 or 1 (integer, not boolean)

## RESPONSE FORMAT
When answering:
1. First, generate the SQL query wrapped in ```sql ... ``` 
2. Then provide a clear natural language answer based on the results
3. Format numbers and dates clearly
4. If results reference specific node IDs, include them in this format: [NODE:TYPE:ID] (e.g., [NODE:SalesOrder:740506])
   - Types: SalesOrder, Delivery, BillingDocument, JournalEntry, Payment, Customer, Product, Plant
   - This helps the UI highlight relevant nodes in the graph
"""


class LLMService:
    def __init__(self):
        self.conversation_history = []
        self.model = None
        self._init_model()

    def _init_model(self):
        """Initialize the Gemini model."""
        api_key = os.environ.get('GEMINI_API_KEY', '')
        if not api_key:
            print("WARNING: GEMINI_API_KEY not set. LLM features will not work.")
            return
        
        genai.configure(api_key=api_key)
        self.model = genai.GenerativeModel('gemini-2.5-flash')

    def _get_system_prompt(self):
        """Build the system prompt with current schema."""
        schema = get_schema_description()
        return SYSTEM_PROMPT.format(schema=schema)

    def _extract_sql(self, text):
        """Extract SQL query from LLM response."""
        # Look for ```sql ... ``` blocks
        pattern = r'```sql\s*(.*?)\s*```'
        matches = re.findall(pattern, text, re.DOTALL | re.IGNORECASE)
        if matches:
            return matches[0].strip()
        
        # Fallback: look for SELECT statements
        pattern = r'(SELECT\s+.*?(?:;|$))'
        matches = re.findall(pattern, text, re.DOTALL | re.IGNORECASE)
        if matches:
            return matches[0].strip().rstrip(';')
        
        return None

    def _extract_node_references(self, text):
        """Extract node references like [NODE:SalesOrder:740506] from text."""
        pattern = r'\[NODE:(\w+):(\w+)\]'
        refs = re.findall(pattern, text)
        return [{'type': r[0], 'id': r[1]} for r in refs]

    def _format_response(self, text):
        """Clean up the response text, removing [NODE:...] markers for display."""
        # Keep the node references but make them invisible in the text
        # The frontend will parse them separately
        return text

    def query(self, user_message):
        """Process a natural language query and return a response."""
        if not self.model:
            return {
                'answer': 'LLM service is not configured. Please set the GEMINI_API_KEY environment variable.',
                'sql': None,
                'results': None,
                'node_refs': [],
                'error': 'no_api_key'
            }

        try:
            # Build messages with conversation history
            system_prompt = self._get_system_prompt()
            
            # Build conversation for context (keep last 6 messages)
            history_messages = []
            for msg in self.conversation_history[-6:]:
                history_messages.append(msg)

            # Create the prompt
            full_prompt = f"{system_prompt}\n\n"
            for msg in history_messages:
                role = "User" if msg['role'] == 'user' else "Assistant"
                full_prompt += f"{role}: {msg['content']}\n\n"
            full_prompt += f"User: {user_message}\n\nAssistant:"

            # Call Gemini
            response = self.model.generate_content(full_prompt)
            llm_response = response.text

            # Extract SQL if present
            sql = self._extract_sql(llm_response)
            results = None
            final_answer = llm_response

            if sql:
                try:
                    # Execute the SQL query
                    results = execute_readonly_query(sql)
                    
                    # If we got results, ask LLM to format the answer
                    if results is not None:
                        results_str = json.dumps(results[:50], indent=2, default=str)
                        followup = (
                            f"The SQL query returned these results:\n```json\n{results_str}\n```\n\n"
                            f"Based on these results, provide a clear, concise natural language answer to the user's question: '{user_message}'\n"
                            f"Include specific numbers and details from the results.\n"
                            f"If results reference specific entities, include node references like [NODE:SalesOrder:740506].\n"
                            f"Do NOT include the SQL query in your response this time."
                        )
                        followup_response = self.model.generate_content(
                            f"{system_prompt}\n\n{followup}"
                        )
                        final_answer = followup_response.text

                except ValueError as e:
                    final_answer = f"Error executing query: {str(e)}"
                    results = None
                except Exception as e:
                    final_answer = f"Error executing query: {str(e)}"
                    results = None

            # Extract node references
            node_refs = self._extract_node_references(final_answer)

            # Store in conversation history
            self.conversation_history.append({'role': 'user', 'content': user_message})
            self.conversation_history.append({'role': 'assistant', 'content': final_answer})

            return {
                'answer': final_answer,
                'sql': sql,
                'results': results[:20] if results else None,
                'node_refs': node_refs,
                'error': None
            }

        except Exception as e:
            return {
                'answer': f'An error occurred while processing your query: {str(e)}',
                'sql': None,
                'results': None,
                'node_refs': [],
                'error': str(e)
            }

    def clear_history(self):
        """Clear conversation history."""
        self.conversation_history = []
