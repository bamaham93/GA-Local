function submitWithNotes(formId, notesId) {
    var notes = document.getElementById('id_worker_notes').value;
    document.getElementById(notesId).value = notes;
    document.getElementById(formId).submit();
}
