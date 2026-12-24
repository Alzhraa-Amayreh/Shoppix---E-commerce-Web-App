// SCRUM-16. Display the server quote without recalculating money in JavaScript.
(() => {
    const root = document.querySelector("#checkout");
    const feedback = root.querySelector("#checkout-status");
    const retry = root.querySelector("#retry");
    const summary = root.querySelector("#checkout-summary");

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
            summary.hidden = false;
        } catch {
            feedback.textContent = "Could not load your order. Please try again.";
            retry.hidden = false;
        }
    }

    retry.onclick = load;
    load();
})();
