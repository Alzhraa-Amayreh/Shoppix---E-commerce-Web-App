// SCRUM-15. The server owns all prices, quantities and totals.
(() => {
    const cart = document.querySelector("#cart");
    const form = document.querySelector("#cart-add");
    // Back/forward navigation can restore an old item count from the page cache.
    window.addEventListener("pageshow", event => {
        if (event.persisted) window.location.reload();
    });
    if (!cart && !form) return;

    const root = cart || form;
    const feedback = document.querySelector("#cart-status");
    const csrf = root.querySelector("[name=csrfmiddlewaretoken]").value;
    let busy = false;

    async function request(url, method = "GET", data, message = "") {
        if (busy) return;
        busy = true;
        root.setAttribute("aria-busy", "true");
        feedback.classList.remove("error");
        feedback.textContent = method === "GET" ? "Loading cart…" : "Saving changes…";
        try {
            const response = await fetch(url, {
                method,
                headers: {"Content-Type": "application/json", "X-CSRFToken": csrf},
                body: JSON.stringify(data),
            });
            const result = await response.json();
            if (!response.ok) {
                feedback.classList.add("error");
                feedback.textContent = result.detail || "Please check the quantity and try again.";
                return;
            }
            document.querySelector("#cart-badge").textContent = result.item_count;
            if (cart) render(result);
            if (form) form.reset();
            feedback.textContent = message;
        } catch {
            feedback.classList.add("error");
            feedback.textContent = "Could not confirm your changes. Reload to check your cart.";
        } finally {
            root.removeAttribute("aria-busy");
            busy = false;
        }
    }

    function render(result) {
        // Restore keyboard focus after a quantity change replaces the rows.
        const focused = document.activeElement.id;
        document.querySelector("#cart-items").replaceChildren(...result.items.map(itemRow));
        document.querySelector("#cart-empty").hidden = result.items.length > 0;
        document.querySelector("#cart-count").textContent =
            "(" + result.item_count + (result.item_count === 1 ? " item)" : " items)");
        document.querySelector("#cart-total").textContent = "$" + result.subtotal;
        document.querySelector("#checkout-link").hidden =
            !result.items.length || result.items.some(item => !item.enough_stock);
        document.querySelector("#cart-summary").hidden = false;
        if (focused) document.getElementById(focused)?.focus({preventScroll: true});
    }

    function itemRow(item) {
        const row = document.querySelector("#cart-row").content.firstElementChild.cloneNode(true);
        row.querySelector("h2").textContent = item.name;
        row.querySelector(".unit-price").textContent = "$" + item.unit_price + " each";
        row.querySelector(".line-total").textContent = "$" + item.line_total;
        const image = row.querySelector("img");
        image.hidden = false;
        image.onerror = () => {
            image.onerror = null;
            image.src = image.dataset.fallback;
        };
        const safeImage = /^(https?:\/\/|\/(?!\/))/i.test(item.image_url);
        image.src = safeImage ? item.image_url : image.dataset.fallback;

        const url = cart.dataset.itemsUrl + item.id + "/";
        const change = quantity => request(url, "PATCH", {quantity}, "Quantity updated.");
        const less = row.querySelector(".less");
        const more = row.querySelector(".more");
        const reset = row.querySelector(".reset");
        const remove = row.querySelector(".remove");
        row.querySelector("output").textContent = item.quantity;
        less.id = "less-" + item.id;
        more.id = "more-" + item.id;
        less.setAttribute("aria-label", "Decrease quantity of " + item.name);
        more.setAttribute("aria-label", "Increase quantity of " + item.name);
        remove.setAttribute("aria-label", "Remove " + item.name);
        less.disabled = item.quantity <= 1 || !item.in_stock;
        more.disabled = !item.enough_stock;
        less.onclick = () => change(item.quantity - 1);
        more.onclick = () => change(item.quantity + 1);
        remove.onclick = () => request(url, "DELETE", undefined, "Item removed.");
        if (!item.enough_stock) {
            row.querySelector(".stock-warning").textContent = item.in_stock
                ? "Stock changed. Reduce this quantity." : "Unavailable. Remove this item.";
            reset.hidden = !item.in_stock;
            reset.onclick = () => change(1);
        }
        return row;
    }

    if (form) {
        form.onsubmit = event => {
            event.preventDefault();
            request(form.action, "POST", {
                product_id: Number(form.elements.product_id.value),
                quantity: form.elements.quantity.valueAsNumber,
            }, "Added to your cart.");
        };
    }
    if (cart) request(cart.dataset.url);
})();
