# Test payments

The adapter uses PayPal Sandbox only. Set `PAYPAL_SANDBOX_CLIENT_ID` and
`PAYPAL_SANDBOX_CLIENT_SECRET` in the server environment, restart Django and
use a sandbox buyer. The card button is shown only when PayPal allows it.
Enter payment data only in PayPal's hosted interface. Never commit credentials.

For a local lab demo without credentials, enable Django debug mode and set
`SHOPPIX_PAYMENT_DEMO=1` in a disposable development database. The two
simulation buttons update that database, including stock on approval.
Leave the flag unset on deployed instances. Without either mode the order
remains pending. Cash on delivery does not use this service.

1. Add an item, open checkout, choose PayPal or Card and place the order.
2. Select **Continue to payment** and approve or decline the test payment.
3. Check the payment status and cart. A successful payment deducts inventory
   once. A declined one preserves the cart. A timeout leaves payment pending.
4. Run `python manage.py test payments` to execute the offline gateway tests.
