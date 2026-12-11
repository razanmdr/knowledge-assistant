export const json = (body, status = 200) => ({
  status,
  contentType: "application/json",
  body: JSON.stringify(body),
});

export const doc = (source, chunks, access = "public", has_images = false) => ({ source, chunks, access, has_images });

export const USERS = [
  { id: "lena", name: "Lena Schmidt", department: "IT", roles: ["admin"] },
  { id: "anna", name: "Anna Becker", department: "Personal", roles: ["hr"] },
  { id: "guest", name: "Gast", department: "Ohne Anmeldung", roles: [] },
];
