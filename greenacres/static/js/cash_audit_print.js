(function () {
  function printCashAudit(targetId, title) {
    var content = document.getElementById(targetId);
    if (!content) return;

    var printWindow = window.open('', '_blank', 'width=900,height=700');
    if (!printWindow) return;
    var printableContent = content.cloneNode(true);
    printableContent.querySelectorAll('[data-print-exclude]').forEach(function (element) {
      element.remove();
    });

    printWindow.document.open();
    printWindow.document.write('<!DOCTYPE html>'
      + '<html lang="en"><head>'
      + '<meta charset="UTF-8">'
      + '<title>' + title + '</title>'
      + '<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css"'
      + ' integrity="sha384-QWTKZyjpPEjISv5WaRU9OFeRpok6YctnYmDr5pNlyT2bRjXh0JMhjY6hW+ALEwIH"'
      + ' crossorigin="anonymous">'
      + '<style>body{padding:2rem}@media print{body{padding:0}}</style>'
      + '</head><body>'
      + '<h2 class="mb-3">' + title + '</h2>'
      + printableContent.innerHTML
      + '<script>window.onload=function(){window.print();window.close();}<\\/script>'
      + '</body></html>');
    printWindow.document.close();
  }

  document.addEventListener('click', function (event) {
    var button = event.target.closest('[data-cash-audit-print]');
    if (!button) return;
    printCashAudit(button.dataset.cashAuditPrint, button.dataset.printTitle || 'Cash Drawer Audit');
  });
})();
