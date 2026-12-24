// SCRUM-18: approval in the browser is only a request for server verification.
(() => {
    const root = document.querySelector("#payment");
    const info = root.querySelector("#payment-status");
    async function send(action, provider_id) {
        info.textContent = "Checking payment…";
        const response = await fetch(root.dataset.url, {
            method: "POST",
            headers: {"Content-Type": "application/json",
                      "X-CSRFToken": root.querySelector("[name=csrfmiddlewaretoken]").value},
            body: JSON.stringify({action, provider_id}),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail);
        info.textContent = "";
        if (result.status !== "Pending") window.location.reload();
        return result.provider_id;
    }
    const report = err => {
        info.textContent = err?.message || "Could not verify payment. Reload this order to retry.";
    };

    if (root.dataset.mode === "demo") {
        async function simulate(action) {
            const buttons = root.querySelectorAll("button");
            buttons.forEach(button => button.disabled = true);
            try {
                await send(action, await send("start"));
            } catch (error) {
                report(error);
                buttons.forEach(button => button.disabled = false);
            }
        }
        root.querySelector("#approve").onclick = () => simulate("demo-approve");
        root.querySelector("#decline").onclick = () => simulate("demo-decline");
    } else if (root.dataset.mode === "sandbox") {
        if (!window.paypal) return report();
        const buttons = paypal.Buttons({
            fundingSource: root.dataset.method === "CARD" ? paypal.FUNDING.CARD : paypal.FUNDING.PAYPAL,
            createOrder: () => send("start"),
            onApprove: data => send("capture", data.orderID).catch(report),
            onCancel: () => { info.textContent = "Payment cancelled. Your order is still pending."; },
            onError: () => report(),
        });
        if (buttons.isEligible()) buttons.render("#paypal-buttons").catch(() => report());
        else info.textContent = "This method is unavailable. Choose another payment method at checkout.";
    }
})();
