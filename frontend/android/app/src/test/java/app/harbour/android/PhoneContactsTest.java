package app.harbour.android;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertThrows;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.provider.ContactsContract;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowContentResolver;

/** Run with `./gradlew test`. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35, application = android.app.Application.class)
public class PhoneContactsTest {

    private static final String KIND = "vnd.android.cursor.item/";

    private final Context context = RuntimeEnvironment.getApplication();

    /** A phone's contacts, in the order Android gives the rows. Its columns are the ones it's asked for. */
    private static class Book extends ContentProvider {

        /** Null when the phone's contacts can't be reached. */
        List<Object[]> rows = new ArrayList<>();

        /** One detail of a person: `data` is what Android keeps in DATA1 to DATA4. */
        Book row(long person, String name, String kind, String... data) {
            rows.add(new Object[] { person, name, KIND + kind, data[0], data[1], data[2], data[3] });
            return this;
        }

        @Override
        public Cursor query(Uri uri, String[] columns, String where, String[] args, String order) {
            if (rows == null) return null;
            String[] asked = { "contact_id", "display_name", "mimetype", "data1", "data2", "data3", "data4" };
            assertArrayEquals(asked, columns);
            MatrixCursor cursor = new MatrixCursor(columns);
            for (Object[] row : rows) if (List.of(args).contains((String) row[2])) cursor.addRow(row);
            return cursor;
        }

        @Override
        public boolean onCreate() {
            return true;
        }

        @Override
        public String getType(Uri uri) {
            return null;
        }

        @Override
        public Uri insert(Uri uri, ContentValues values) {
            throw new AssertionError("The phone's contacts are only read");
        }

        @Override
        public int update(Uri uri, ContentValues values, String where, String[] args) {
            throw new AssertionError("The phone's contacts are only read");
        }

        @Override
        public int delete(Uri uri, String where, String[] args) {
            throw new AssertionError("The phone's contacts are only read");
        }
    }

    private List<JSONObject> read(Book book) throws Exception {
        ShadowContentResolver.registerProviderInternal(ContactsContract.AUTHORITY, book);
        return new ArrayList<>(PhoneContactsPlugin.everyone(context));
    }

    @Test
    public void everythingAboutAPersonComesTogether() throws Exception {
        List<JSONObject> people = read(new Book()
            .row(7, "Ana Reyes", "name", "Ana Reyes", "Ana", "Reyes", null)
            .row(7, "Ana Reyes", "phone_v2", "07400 123456", "2", null, "+447400123456")
            .row(7, "Ana Reyes", "phone_v2", "020 7946 0001", "3", null, null)
            .row(7, "Ana Reyes", "email_v2", " ana@example.com ", "1", null, null)
            .row(7, "Ana Reyes", "organization", "Harbour Homes", "1", null, "Manager")
            .row(7, "Ana Reyes", "nickname", "Annie", "1", null, null)
            .row(9, "Mum", "name", "Mum", "Mum", null, null));
        assertEquals(2, people.size());
        JSONObject ana = people.get(0);
        assertEquals("7", ana.getString("id"));
        assertEquals("Ana Reyes", ana.getString("name"));
        assertEquals("Ana", ana.getString("given"));
        assertEquals("Reyes", ana.getString("family"));
        assertEquals("[\"07400 123456\",\"020 7946 0001\"]", ana.getJSONArray("phones").toString());
        assertEquals("[\"ana@example.com\"]", ana.getJSONArray("emails").toString());
        assertEquals("Harbour Homes", ana.getString("org"));
        assertEquals("Manager", ana.getString("title"));
        assertEquals("Annie", ana.getString("nickname"));
        assertEquals("Mum", people.get(1).getString("name"));
        assertEquals(0, people.get(1).getJSONArray("phones").length());
    }

    /** Someone saved in two accounts has two names, and the halves mustn't be mixed. */
    @Test
    public void aFullNameWinsOverHalfOfOne() throws Exception {
        JSONObject person = read(new Book()
            .row(1, "Joanna Reyes", "name", "Jo", "Jo", null, null)
            .row(1, "Joanna Reyes", "name", "Joanna Reyes", "Joanna", "Reyes", null)
            .row(1, "Joanna Reyes", "name", "J Marsh", "J", "Marsh", null)).get(0);
        assertEquals("Joanna Reyes", person.getString("given") + " " + person.getString("family"));
    }

    /** Sending an empty list would take everyone off the Contacts page. */
    @Test
    public void contactsOutOfReachAreNotAnEmptyPhone() {
        Book book = new Book();
        book.rows = null;
        assertThrows(RuntimeException.class, () -> read(book));
    }
}
