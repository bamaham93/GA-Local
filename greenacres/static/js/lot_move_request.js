function submitWithNotes(formId, notesId) {
    var notesField = document.getElementById('id_worker_notes');
    var notes = notesField ? notesField.value : '';
    document.getElementById(notesId).value = notes;
    document.getElementById(formId).submit();
}
