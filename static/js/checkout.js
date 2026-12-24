// SCRUM-16. Display the server quote without recalculating money in JavaScript.
(() => {
    const root = document.querySelector("#checkout");
    const feedback = root.querySelector("#checkout-status");
    const retry = root.querySelector("#retry");
    const summary = root.querySelector("#checkout-summary");

    const form = root.querySelector("#place-order");
    const submit = form.querySelector("button");
    const error = form.querySelector("#order-error");
    let reviewedQuote;

    function itemRow(item) {
        const row = document.createElement("li");
        const label = document.createElement("span");
        label.textContent = item.quantity + " × " + item.name;
        const amount = document.createElement("strong");
        amount.textContent = "$" + item.line_total;
        row.append(label, amount);
        return row;
    }

    async function load() {
        retry.hidden = true;
        summary.hidden = true;
        form.hidden = true;
        error.textContent = "";
        feedback.textContent = "Loading your order…";
        try {
            const response = await fetch(root.dataset.url, {cache: "no-store"});
            const quote = await response.json();
            if (response.status === 400) {
                feedback.textContent = quote.detail;
                return;
            }
            if (!response.ok) throw new Error();
            root.querySelector("#checkout-items").replaceChildren(...quote.items.map(itemRow));
            for (const field of ["subtotal", "tax", "shipping_fee", "total"]) {
                root.querySelector("#" + field).textContent = "$" + quote[field];
            }
            document.querySelector("#cart-badge").textContent = quote.item_count;
            feedback.textContent = "";
            reviewedQuote = quote.quote_id;
            summary.hidden = false;
            form.hidden = false;
        } catch {
            feedback.textContent = "Could not load your order. Please try again.";
            retry.hidden = false;
        }
    }

    // SCRUM-17. Never collect card details or claim an online payment succeeded.
    form.onchange = () => {
        form.querySelector("#payment-note").textContent = form.elements.payment_method.value === "COD"
            ? "Pay the order total when your delivery arrives."
            : "After placing your order, continue to test payment. No real charge will be made.";
    };

    function showResult(order) {
        const cod = order.payment_method === "COD";
        const result = root.querySelector("#order-result");
        result.querySelector("h2").textContent = "Order #" + order.id +
            (cod ? " placed" : " awaiting payment");
        result.querySelector("p").textContent = cod
            ? "Your order is pending. Pay $" + order.total + " on delivery."
            : "No payment was taken. Your cart is unchanged and stock is not reserved.";
        result.querySelector("#track-order").href = order.tracking_url;
        if (cod) {
            document.querySelector("#cart-badge").textContent = "0";
        } else {
            const pay = document.createElement("a");
            pay.href = order.payment_url;
            pay.textContent = "Continue to payment";
            result.querySelector("#track-order").before(pay);
        }
        root.querySelector("#edit-cart").hidden = true;
        form.hidden = true;
        result.hidden = false;
        result.focus();
    }

    form.onsubmit = async event => {
        event.preventDefault();
        if (submit.disabled || form.hidden) return;
        const address = form.elements.shipping_address.value.trim();
        if (!address) {
            error.textContent = "Enter a delivery address.";
            form.elements.shipping_address.focus();
            return;
        }
        const order = {shipping_address: address, payment_method: form.elements.payment_method.value,
                       quote_id: reviewedQuote};
        error.textContent = "";
        submit.disabled = true;
        form.elements.shipping_address.readOnly = true;
        form.querySelector("fieldset").disabled = true;
        submit.textContent = "Placing order…";
        form.setAttribute("aria-busy", "true");
        try {
            const response = await fetch(form.action, {
                method: "POST",
                headers: {"Content-Type": "application/json",
                          "X-CSRFToken": form.elements.csrfmiddlewaretoken.value},
                body: JSON.stringify(order),
            });
            const data = await response.json();
            if (response.ok) {
                showResult(data);
            } else if (response.status === 403) {
                error.textContent = "Your session expired. Reload this page to sign in again.";
            } else if (response.status === 400 || response.status === 409) {
                feedback.textContent = data.detail;
                form.hidden = summary.hidden = true;
                retry.hidden = false;
                retry.textContent = "Review cart again";
                retry.focus();
            } else {
                throw new Error();
            }
        } catch {
            error.textContent = "Could not confirm your order. Check your cart before trying again.";
        } finally {
            submit.disabled = false;
            form.elements.shipping_address.readOnly = false;
            form.querySelector("fieldset").disabled = false;
            submit.textContent = "Place Order";
            form.removeAttribute("aria-busy");
        }
    };

    retry.onclick = load;
    load();
})();
