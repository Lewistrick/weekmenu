// Send queue for the shopping pages, so bad reception in a shop doesn't slow you down.
//
// A tap on a shop-page form (form[data-queue], e.g. 🛒 or "?") changes the page
// right away and stores the request on the phone (localStorage). Requests
// are then sent one by one in the background; when a send fails (no signal,
// timeout, server error) it is retried with a growing pause, and straight away
// when the phone comes back online. Changes still waiting survive a page reload
// and are shown again on the shop page.
//
// The server treats each request as "set this state" (in basket yes/no, to
// check), so sending one twice after a dropped answer does no harm.
//
// Pages turn this on with partials/shopping-sync.html (#shopping-sync), which
// also shows the status. Links and forms with data-queue-wait hold off until the
// queue is empty; a page with data-queue-reload reloads once the changes that
// were waiting when it loaded have been sent, so its server numbers are right.
(function () {
    if (window.shoppingQueueLoaded) {
        return;
    }
    window.shoppingQueueLoaded = true;

    var status = document.getElementById("shopping-sync");
    if (!status) {
        return;
    }

    var KEY = "weekmenu.shopping.queue." + status.dataset.owner;
    var HEADER = "X-Shopping-Queue";
    var TIMEOUT_MS = 15000;
    var FIRST_DELAY_MS = 1000;
    var MAX_DELAY_MS = 30000;
    var QUIET_MS = 1500; // don't flash "sending" for requests that are quick

    var memory = []; // used when the browser refuses storage
    var useMemory = false;
    var sending = false;
    var failing = false;
    var loggedOut = false;
    var delay = FIRST_DELAY_MS;
    var retryTimer = null;
    var renderTimer = null;
    var whenSent = null;

    function load() {
        if (!useMemory) {
            try {
                var raw = window.localStorage.getItem(KEY);
                return raw ? JSON.parse(raw) : [];
            } catch (error) {
                useMemory = true;
            }
        }
        return memory.slice();
    }

    function save(queue) {
        memory = queue.slice();
        if (useMemory) {
            return;
        }
        try {
            window.localStorage.setItem(KEY, JSON.stringify(queue));
        } catch (error) {
            useMemory = true;
        }
    }

    function remove(id) {
        save(load().filter(function (entry) {
            return entry.id !== id;
        }));
    }

    // --- Status line --------------------------------------------------------

    function render() {
        clearTimeout(renderTimer);
        var queue = load();
        if (!queue.length) {
            status.hidden = true;
            return;
        }
        var tpl;
        if (loggedOut) {
            tpl = status.dataset.loginTpl;
        } else if (failing) {
            tpl = status.dataset.offlineTpl;
        } else {
            var waited = Date.now() - queue[0].at;
            if (waited < QUIET_MS) {
                status.hidden = true;
                renderTimer = setTimeout(render, QUIET_MS - waited);
                return;
            }
            tpl = status.dataset.pendingTpl;
        }
        status.textContent = tpl.replace("{count}", queue.length);
        status.hidden = false;
    }

    // --- Sending ------------------------------------------------------------

    function classify(response) {
        if (response.type === "opaqueredirect" || response.status === 401 || response.status === 403) {
            return "login"; // the session ran out: keep everything until logged in
        }
        if (response.ok) {
            return "sent";
        }
        if (response.status >= 400 && response.status < 500 && response.status !== 408 && response.status !== 429) {
            return "drop"; // the server will never accept this one
        }
        return "retry";
    }

    function post(entry) {
        var controller = window.AbortController ? new AbortController() : null;
        var timer = setTimeout(function () {
            if (controller) {
                controller.abort();
            }
        }, TIMEOUT_MS);
        var headers = {};
        headers[HEADER] = "1";
        return fetch(entry.url, {
            method: "POST",
            body: new URLSearchParams(entry.fields),
            headers: headers,
            credentials: "same-origin",
            redirect: "manual",
            signal: controller ? controller.signal : undefined,
        }).then(classify, function () {
            return "retry";
        }).then(function (result) {
            clearTimeout(timer);
            return result;
        });
    }

    function send() {
        if (sending) {
            return;
        }
        clearTimeout(retryTimer);
        var queue = load();
        if (!queue.length) {
            failing = false;
            render();
            sent();
            return;
        }
        sending = true;
        var entry = queue[0];
        post(entry).then(function (result) {
            sending = false;
            if (result === "sent" || result === "drop") {
                remove(entry.id);
                failing = false;
                loggedOut = false;
                delay = FIRST_DELAY_MS;
                send();
                return;
            }
            if (result === "login") {
                loggedOut = true;
                render();
                return;
            }
            failing = true;
            render();
            retryTimer = setTimeout(send, delay);
            delay = Math.min(delay * 2, MAX_DELAY_MS);
        });
    }

    function retryNow() {
        delay = FIRST_DELAY_MS;
        send();
    }

    var reloadWhenSent = status.hasAttribute("data-queue-reload") && load().length > 0;

    function sent() {
        if (reloadWhenSent) {
            reloadWhenSent = false;
            window.location.reload();
            return;
        }
        if (whenSent) {
            var action = whenSent;
            whenSent = null;
            action();
        }
    }

    // --- Updating the shop page right away -----------------------------------

    function rowFor(fields) {
        var rows = document.querySelectorAll(".shopping-item[data-ingredient-id]");
        for (var i = 0; i < rows.length; i++) {
            if (rows[i].dataset.ingredientId === fields.ingredient_id && rows[i].dataset.unit === fields.unit) {
                return rows[i];
            }
        }
        return null;
    }

    function changeBasketCount(delta) {
        var link = document.querySelector("[data-basket-count]");
        if (!link) {
            return;
        }
        var count = Math.max(0, parseInt(link.dataset.basketCount, 10) + delta);
        link.dataset.basketCount = count;
        link.textContent = link.dataset.tpl.replace("{count}", count);
        link.hidden = count === 0;
    }

    function setInBasket(row, inBasket) {
        if (row.classList.contains("shopping-item--basket") === inBasket) {
            return; // already so (e.g. replaying a change the server has)
        }
        row.classList.toggle("shopping-item--basket", inBasket);
        var form = row.querySelector('form[data-queue="basket"]');
        form.elements.in_basket.value = inBasket ? "0" : "1";
        var button = form.querySelector("button");
        var label = inBasket ? button.dataset.labelOut : button.dataset.labelIn;
        button.classList.toggle("icon-btn--active", inBasket);
        button.setAttribute("aria-pressed", inBasket ? "true" : "false");
        button.title = label;
        button.setAttribute("aria-label", label);
        var toCheck = row.querySelector('form[data-queue="to-check"]');
        if (toCheck) {
            toCheck.hidden = inBasket;
        }
        // Like the server: items left first, basket items last.
        var list = row.parentNode;
        if (inBasket) {
            list.appendChild(row);
        } else {
            list.insertBefore(row, list.querySelector(".shopping-item--basket"));
        }
        changeBasketCount(inBasket ? 1 : -1);
    }

    function refreshShelf(shelf) {
        var rows = shelf.querySelectorAll(".shopping-item");
        if (!rows.length) {
            shelf.remove();
            return;
        }
        var left = shelf.querySelectorAll(".shopping-item:not(.shopping-item--basket)").length;
        shelf.querySelector(".shopping-shelf-status").textContent = left
            ? shelf.dataset.leftTpl.replace("{count}", left)
            : shelf.dataset.doneText;
        shelf.open = left > 0;
    }

    function refreshProgress() {
        var progress = document.getElementById("shopping-progress");
        if (!progress) {
            return;
        }
        var total = document.querySelectorAll(".shopping-item").length;
        var done = document.querySelectorAll(".shopping-item--basket").length;
        var bar = progress.querySelector(".progress");
        bar.setAttribute("aria-valuemax", total);
        bar.setAttribute("aria-valuenow", done);
        progress.querySelector(".progress-bar").style.width = (total ? Math.floor(done * 100 / total) : 0) + "%";
        progress.querySelector(".section-hint").textContent = progress.dataset.tpl
            .replace("{done}", done)
            .replace("{total}", total);
    }

    function apply(entry) {
        var row = rowFor(entry.fields);
        if (!row) {
            return;
        }
        var shelf = row.closest(".shopping-shelf");
        if (entry.kind === "to-check") {
            if (row.classList.contains("shopping-item--basket")) {
                changeBasketCount(-1);
            }
            row.remove();
        } else {
            setInBasket(row, entry.fields.in_basket === "1");
        }
        if (shelf) {
            refreshShelf(shelf);
        }
        refreshProgress();
    }

    // --- Wiring -------------------------------------------------------------

    function fieldsOf(form) {
        var fields = {};
        new FormData(form).forEach(function (value, name) {
            fields[name] = String(value);
        });
        return fields;
    }

    document.addEventListener("submit", function (event) {
        var form = event.target;
        if (form.matches("form[data-queue]")) {
            event.preventDefault();
            var entry = {
                id: Date.now() + "-" + Math.random().toString(36).slice(2),
                url: form.action,
                kind: form.dataset.queue,
                fields: fieldsOf(form),
                at: Date.now(),
            };
            var queue = load();
            queue.push(entry);
            save(queue);
            apply(entry);
            render();
            send();
        } else if (form.matches("form[data-queue-wait]") && load().length) {
            event.preventDefault();
            whenSent = function () {
                form.submit();
            };
            retryNow();
        }
    });

    document.addEventListener("click", function (event) {
        var link = event.target.closest && event.target.closest("a[data-queue-wait]");
        if (!link || !load().length) {
            return;
        }
        event.preventDefault();
        whenSent = function () {
            window.location.href = link.href;
        };
        retryNow();
    });

    window.addEventListener("online", retryNow);
    document.addEventListener("visibilitychange", function () {
        if (document.visibilityState === "visible") {
            retryNow();
        }
    });

    // Changes from before a reload: show them again, then (re)send.
    load().forEach(apply);
    render();
    send();
})();
