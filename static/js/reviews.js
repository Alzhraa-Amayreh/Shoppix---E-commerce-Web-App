// SCRUM-21. The API decides which delivered orders can still be reviewed.
(() => {
    const root = document.querySelector("#reviews");
    const form = root.querySelector("#review-form");
    const feedback = root.querySelector("#reviews-status");
    const previous = root.querySelector("#reviews-previous");
    const next = root.querySelector("#reviews-next");
    const retry = root.querySelector("#reviews-retry");
    let page = 1;

    function reviewRow(review) {
        const row = document.createElement("article");
        const rating = document.createElement("strong");
        rating.textContent = review.rating + " / 5 · Verified purchase";
        const comment = document.createElement("p");
        comment.textContent = review.comment;
        row.append(rating, comment);
        return row;
    }

    function render(data) {
        root.querySelector("#reviews-summary").textContent = data.count
            ? data.average + " / 5 · " + data.count + (data.count === 1 ? " review" : " reviews")
            : "No reviews yet.";
        root.querySelector("#review-list").replaceChildren(...data.results.map(reviewRow));
        page = data.page;
        previous.hidden = page === 1;
        next.hidden = page === data.pages;
        if (form) {
            const selected = form.elements.order_id.value;
            const options = data.eligible_orders.map(id => new Option("Order #" + id, id));
            form.elements.order_id.replaceChildren(...options);
            if (data.eligible_orders.includes(Number(selected))) form.elements.order_id.value = selected;
            form.hidden = !options.length;
        }
    }

    async function request(target, options = {}) {
        if (root.hasAttribute("aria-busy")) return;
        const posting = options.method === "POST";
        root.setAttribute("aria-busy", "true");
        retry.hidden = true;
        feedback.classList.remove("error");
        feedback.textContent = posting ? "Posting your review…" : "Loading reviews…";
        root.querySelectorAll("button").forEach(button => button.disabled = true);
        try {
            const response = await fetch(root.dataset.url + "?page=" + target, options);
            const data = await response.json();
            if (!response.ok) {
                feedback.classList.add("error");
                feedback.textContent = data.detail || "Could not load reviews.";
                retry.hidden = false;
                return;
            }
            if (posting) form.reset();
            render(data);
            feedback.textContent = posting ? "Your review is now visible." : "";
        } catch {
            feedback.classList.add("error");
            feedback.textContent = posting ? "Reload reviews to check your post." : "Could not load reviews.";
            retry.hidden = false;
        } finally {
            root.removeAttribute("aria-busy");
            root.querySelectorAll("button").forEach(button => button.disabled = false);
        }
    }

    previous.onclick = () => request(page - 1);
    next.onclick = () => request(page + 1);
    retry.onclick = () => request(page);
    if (form) {
        form.onsubmit = event => {
            event.preventDefault();
            const fields = form.elements;
            request(1, {
                method: "POST",
                headers: {"Content-Type": "application/json", "X-CSRFToken": fields.csrfmiddlewaretoken.value},
                body: JSON.stringify({
                    order_id: Number(fields.order_id.value),
                    rating: Number(fields.rating.value),
                    comment: fields.comment.value,
                }),
            });
        };
    }
    request(1);
})();
