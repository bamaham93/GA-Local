(function () {
  function labelTable(table) {
    var headers = Array.from(table.querySelectorAll('thead th')).map(function (header) {
      return (header.dataset.mobileLabel || header.textContent || '').trim();
    });

    table.querySelectorAll('tbody tr, tfoot tr').forEach(function (row) {
      Array.from(row.children).forEach(function (cell, index) {
        if (cell.colSpan && cell.colSpan > 1) {
          cell.dataset.mobileFullWidth = 'true';
        }

        if (!cell.dataset.label && headers[index]) {
          cell.dataset.label = headers[index];
        }
      });
    });
  }

  function labelTables(root) {
    (root || document).querySelectorAll('.mobile-card-table').forEach(labelTable);
  }

  document.addEventListener('DOMContentLoaded', function () {
    labelTables(document);

    if (window.MutationObserver) {
      var observer = new MutationObserver(function (mutations) {
        mutations.forEach(function (mutation) {
          mutation.addedNodes.forEach(function (node) {
            if (node.nodeType !== 1) return;
            if (node.matches && node.matches('.mobile-card-table')) {
              labelTable(node);
            } else if (node.querySelectorAll) {
              labelTables(node);
            }
          });
        });
      });

      observer.observe(document.body, { childList: true, subtree: true });
    }
  });

  document.body.addEventListener('htmx:afterSwap', function (event) {
    labelTables(event.target);
  });
})();
