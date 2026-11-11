
function showAlert(message, type) {

    const existingAlerts = document.querySelectorAll('.custom-alert');
    existingAlerts.forEach(alert => alert.remove());

    const alertDiv = document.createElement('div');
    alertDiv.className = `alert alert-${type} custom-alert alert-dismissible fade show mt-3`;
    alertDiv.innerHTML = `
        ${message}
        <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
    `;


    const button = document.getElementById('generateAnketaLink');
    if (button) {
        button.parentNode.insertBefore(alertDiv, button.nextSibling);
    }
}



