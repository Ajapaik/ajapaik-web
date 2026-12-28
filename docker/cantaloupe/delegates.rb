require 'java'
require '/opt/cantaloupe/lib/postgresql.jar'

java_import 'java.util.Properties'
java_import 'org.postgresql.Driver'

class CustomDelegate
  attr_accessor :context

  UPLOADS_ROOT = '/media/uploads'.freeze
  PTIF_ROOT = '/work/iiif/ajapaik'.freeze
  PTIF_THRESHOLD_PX = (ENV['PTIF_THRESHOLD_PX'] || '2500').to_i

  JDBC_URL = ENV.fetch('AJAPAIK_JDBC_URL', 'jdbc:postgresql://127.0.0.1:5434/rephoto_production')
  JDBC_USER = ENV.fetch('AJAPAIK_DB_USER', 'antigravity_ro')
  JDBC_PASSWORD = ENV.fetch('AJAPAIK_DB_PASSWORD', '')

  @@mutex = Mutex.new
  @@conn = nil

  def self.connection
    if @@conn.nil? || @@conn.isClosed || !@@conn.isValid(2)
      begin
        @@conn&.close
      rescue StandardError
        # ignore close error on broken socket
      end
      props = Properties.new
      props.setProperty('user', JDBC_USER)
      props.setProperty('password', JDBC_PASSWORD)
      @@conn = Driver.new.connect(JDBC_URL, props)
      @@conn.setReadOnly(true)
    end
    @@conn
  end

  def self.lookup_photo(identifier)
    return nil unless identifier =~ /\A\d+\z/

    photo_id = identifier.to_i
    @@mutex.synchronize do
      conn = connection
      stmt = conn.prepareStatement(
        'SELECT image, width, height, soft_deleted FROM project_photo WHERE id = ?'
      )
      stmt.setLong(1, photo_id)
      rs = stmt.executeQuery
      row = nil
      if rs.next
        row = {
          image: rs.getString('image'),
          width: rs.getInt('width'),
          height: rs.getInt('height'),
          soft_deleted: rs.getBoolean('soft_deleted')
        }
      end
      rs.close
      stmt.close
      row
    end
  rescue StandardError => e
    STDERR.puts("Ajapaik Cantaloupe DB lookup error for #{identifier}: #{e.message}")
    @@mutex.synchronize do
      @@conn = nil
    end
    nil
  end

  def deserialize_meta_identifier(_meta_identifier)
    nil
  end

  def serialize_meta_identifier(_components)
    nil
  end

  def pre_authorize(_options = {})
    true
  end

  def authorize(_options = {})
    true
  end

  def filesystemsource_pathname(_options = {})
    identifier = context['identifier'].to_s
    row = self.class.lookup_photo(identifier)
    return nil if row.nil? || row[:soft_deleted]

    image_field = row[:image].to_s
    return nil if image_field.empty?

    rel_path = image_field.sub(%r{\Auploads/}, '')
    # Reject path traversal
    return nil if rel_path.include?('..')

    orig_path = File.join(UPLOADS_ROOT, rel_path)
    ptif_path = File.join(PTIF_ROOT, "#{rel_path}.tif")

    longest_side = [row[:width].to_i, row[:height].to_i].max
    if longest_side > PTIF_THRESHOLD_PX && File.exist?(ptif_path) &&
       (!File.exist?(orig_path) || File.mtime(ptif_path) >= File.mtime(orig_path))
      return ptif_path
    end

    return orig_path if File.exist?(orig_path)
    return ptif_path if File.exist?(ptif_path)

    nil
  end

  def extra_iiif2_information_response_keys(_options = {})
    {}
  end

  def extra_iiif3_information_response_keys(_options = {})
    {}
  end

  def source(_options = {})
    nil
  end

  def overlay(_options = {})
    nil
  end

  def redactions(_options = {})
    []
  end

  def metadata(_options = {})
    nil
  end
end
